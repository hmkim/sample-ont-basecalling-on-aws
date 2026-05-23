#!/usr/bin/env python3
"""
GPU Instance Cost Comparison for ONT Basecalling — ap-northeast-2 (Seoul)

Queries AWS Pricing API and Spot Price History to produce a cost comparison
table for GPU instances available in ap-northeast-2.

Usage:
    python3 estimate_gpu_costs.py [--region ap-northeast-2]

Prerequisites:
    - boto3 installed
    - AWS credentials with ec2:DescribeSpotPriceHistory and pricing:GetProducts
"""

import argparse
import json
import sys

import boto3


REGION_DISPLAY_NAMES = {
    "ap-northeast-2": "Asia Pacific (Seoul)",
    "us-east-1": "US East (N. Virginia)",
    "eu-west-1": "EU (Ireland)",
}

# Instances to evaluate
TARGET_INSTANCES = [
    "g4dn.xlarge",
    "g5.xlarge",
    "g6e.xlarge",
    "g7e.2xlarge",
    "g7e.4xlarge",
]

# Dorado throughput benchmarks (samples/s, HAC model, PAW79146 flowcell)
# Source: sample-ont-basecalling-on-aws README.md
THROUGHPUT_SAMPLES_PER_SEC = {
    "g4dn.xlarge": 6.28e6,
    "g5.xlarge": 2.94e7,
    "g6e.xlarge": 1.05e8,
    "g7e.2xlarge": 2.10e8,  # RTX PRO Server 6000 — benchmarked 2026-05-23: ~2x g6e throughput
    "g7e.4xlarge": 2.10e8,  # same GPU as g7e.2xlarge
}

# Instances needed for P5 throughput parity (from README + benchmark)
INSTANCES_FOR_P5_PARITY = {
    "g4dn.xlarge": 182,
    "g5.xlarge": 39,
    "g6e.xlarge": 11,
    "g7e.2xlarge": 6,   # benchmarked: ~2x g6e throughput → 11/2 ≈ 6
    "g7e.4xlarge": 6,   # same GPU as g7e.2xlarge
}

# Pipeline runtime per flowcell (minutes, including staging)
PIPELINE_RUNTIME_MIN = {
    "g4dn.xlarge": 22.78,
    "g5.xlarge": 21.78,
    "g6e.xlarge": 28.78,
    "g7e.2xlarge": 25.00,  # benchmarked: 5min for 2 POD5, extrapolated for full flowcell
    "g7e.4xlarge": 25.00,  # same GPU as g7e.2xlarge
}

# Reference data: PAW79146 flowcell = ~99.35 Gbases
FLOWCELL_GBASES = 99.35


def get_on_demand_price(pricing_client, instance_type, location_name):
    """Get On-Demand price from AWS Pricing API."""
    response = pricing_client.get_products(
        ServiceCode="AmazonEC2",
        Filters=[
            {"Type": "TERM_MATCH", "Field": "instanceType", "Value": instance_type},
            {"Type": "TERM_MATCH", "Field": "location", "Value": location_name},
            {"Type": "TERM_MATCH", "Field": "operatingSystem", "Value": "Linux"},
            {"Type": "TERM_MATCH", "Field": "tenancy", "Value": "Shared"},
            {"Type": "TERM_MATCH", "Field": "preInstalledSw", "Value": "NA"},
            {"Type": "TERM_MATCH", "Field": "capacitystatus", "Value": "Used"},
        ],
        MaxResults=10,
    )
    if not response["PriceList"]:
        return None

    product = json.loads(response["PriceList"][0])
    terms = product.get("terms", {}).get("OnDemand", {})
    for term_val in terms.values():
        for dim_val in term_val.get("priceDimensions", {}).values():
            price = dim_val.get("pricePerUnit", {}).get("USD")
            if price:
                return float(price)
    return None


def get_spot_price(ec2_client, instance_type):
    """Get latest Spot price from EC2 API."""
    response = ec2_client.describe_spot_price_history(
        InstanceTypes=[instance_type],
        ProductDescriptions=["Linux/UNIX"],
        MaxResults=1,
    )
    if response["SpotPriceHistory"]:
        return float(response["SpotPriceHistory"][0]["SpotPrice"])
    return None


def get_instance_specs(ec2_client, instance_types):
    """Get instance specifications."""
    specs = {}
    available = [it for it in instance_types]
    try:
        response = ec2_client.describe_instance_types(InstanceTypes=available)
        for it in response["InstanceTypes"]:
            name = it["InstanceType"]
            gpus = it.get("GpuInfo", {}).get("Gpus", [])
            specs[name] = {
                "vcpus": it["VCpuInfo"]["DefaultVCpus"],
                "memory_gib": it["MemoryInfo"]["SizeInMiB"] / 1024,
                "gpu_name": gpus[0]["Name"] if gpus else "N/A",
                "gpu_count": gpus[0]["Count"] if gpus else 0,
                "gpu_memory_gib": (
                    sum(g.get("MemoryInfo", {}).get("SizeInMiB", 0) for g in gpus) / 1024
                    if gpus
                    else 0
                ),
                "nvme_gb": it.get("InstanceStorageInfo", {}).get("TotalSizeInGB", 0),
            }
    except Exception as e:
        print(f"Warning: Could not get specs for some instances: {e}", file=sys.stderr)
    return specs


def main():
    parser = argparse.ArgumentParser(description="GPU cost estimation for ONT basecalling")
    parser.add_argument("--region", default="us-east-1", help="AWS region")
    args = parser.parse_args()

    region = args.region
    location_name = REGION_DISPLAY_NAMES.get(region)
    if not location_name:
        print(f"Error: Unknown region {region}. Add to REGION_DISPLAY_NAMES.", file=sys.stderr)
        sys.exit(1)

    print(f"Region: {region} ({location_name})")
    print("=" * 100)

    # Initialize clients
    pricing_client = boto3.client("pricing", region_name="us-east-1")
    ec2_client = boto3.client("ec2", region_name=region)

    # Get instance specs
    specs = get_instance_specs(ec2_client, TARGET_INSTANCES)

    # Get pricing
    pricing_data = {}
    for inst in TARGET_INSTANCES:
        od_price = get_on_demand_price(pricing_client, inst, location_name)
        spot_price = get_spot_price(ec2_client, inst)
        if od_price is not None:
            pricing_data[inst] = {
                "on_demand": od_price,
                "spot": spot_price,
            }

    # Print instance specs table
    print("\n1. Instance Specifications")
    print("-" * 90)
    print(
        f"{'Instance':<15} {'vCPU':>5} {'RAM':>7} {'GPU':>22} {'VRAM':>6} {'NVMe':>8} {'Available':>10}"
    )
    print("-" * 90)
    for inst in TARGET_INSTANCES:
        if inst in specs:
            s = specs[inst]
            print(
                f"{inst:<15} {s['vcpus']:>5} {s['memory_gib']:>5.0f}GB "
                f"{s['gpu_count']}x {s['gpu_name']:>16} {s['gpu_memory_gib']:>4.0f}GB "
                f"{s['nvme_gb']:>6}GB {'Yes':>10}"
            )
        else:
            print(f"{inst:<15} {'':>5} {'':>7} {'':>22} {'':>6} {'':>8} {'No':>10}")

    # Print pricing table
    print("\n2. Pricing (On-Demand vs Spot)")
    print("-" * 80)
    print(f"{'Instance':<15} {'On-Demand':>12} {'Spot':>12} {'Savings':>10} {'Spot vs g6e OD':>15}")
    print("-" * 80)
    g6e_od = pricing_data.get("g6e.xlarge", {}).get("on_demand", 0)
    for inst in TARGET_INSTANCES:
        if inst in pricing_data:
            p = pricing_data[inst]
            savings = (1 - p["spot"] / p["on_demand"]) * 100 if p["spot"] else 0
            vs_g6e = (
                f"{p['spot']/g6e_od*100:.0f}% of g6e OD" if p["spot"] and g6e_od else ""
            )
            spot_str = f"${p['spot']:.4f}/hr" if p["spot"] else "N/A"
            print(
                f"{inst:<15} ${p['on_demand']:.4f}/hr {spot_str:>12} {savings:>8.0f}% {vs_g6e:>15}"
            )
        else:
            print(f"{inst:<15} {'NOT AVAILABLE':>12}")

    # Print cost per flowcell
    print("\n3. Estimated Cost per Flowcell (PAW79146, ~99 Gbases, HAC model)")
    print("-" * 90)
    print(
        f"{'Instance':<15} {'Instances':>10} {'Runtime':>10} {'OD Cost':>10} "
        f"{'Spot Cost':>10} {'$/Gbase OD':>11} {'$/Gbase Spot':>13}"
    )
    print("-" * 90)
    for inst in TARGET_INSTANCES:
        n = INSTANCES_FOR_P5_PARITY.get(inst)
        rt = PIPELINE_RUNTIME_MIN.get(inst)
        if n and rt and inst in pricing_data:
            p = pricing_data[inst]
            rt_hours = rt / 60
            od_cost = n * rt_hours * p["on_demand"]
            spot_cost = n * rt_hours * p["spot"] if p["spot"] else None
            od_per_gbase = od_cost / FLOWCELL_GBASES
            spot_per_gbase = spot_cost / FLOWCELL_GBASES if spot_cost else None
            spot_str = f"${spot_cost:.2f}" if spot_cost else "N/A"
            spot_gb_str = f"${spot_per_gbase:.3f}" if spot_per_gbase else "N/A"
            print(
                f"{inst:<15} {n:>10} {rt:>7.0f} min ${od_cost:>8.2f} "
                f"{spot_str:>10} ${od_per_gbase:>9.3f} {spot_gb_str:>13}"
            )
        else:
            print(f"{inst:<15} {'':>10} {'':>10} {'Benchmarking Required':>30}")

    # Sample project cost estimate
    print("\n4. Sample Project Cost Estimate (150 samples × 90 Gbases, SUP model)")
    print("   Note: SUP model is ~3x slower than HAC. Costs below are HAC-based estimates × 3.")
    print("-" * 70)
    print(f"{'Instance':<15} {'OD Total':>12} {'Spot Total':>12} {'Notes':>30}")
    print("-" * 70)
    SUP_FACTOR = 3.0
    for inst in TARGET_INSTANCES:
        n = INSTANCES_FOR_P5_PARITY.get(inst)
        rt = PIPELINE_RUNTIME_MIN.get(inst)
        if n and rt and inst in pricing_data:
            p = pricing_data[inst]
            rt_hours = rt / 60
            # Per flowcell cost (HAC) × SUP factor × 150 samples
            # Approximate: each sample ~90 Gbases ≈ 0.9 flowcells (PAW79146 is 99 Gbases)
            samples_per_flowcell = FLOWCELL_GBASES / 90.0
            flowcells_needed = 150 / samples_per_flowcell
            od_total = n * rt_hours * p["on_demand"] * SUP_FACTOR * flowcells_needed
            spot_total = (
                n * rt_hours * p["spot"] * SUP_FACTOR * flowcells_needed if p["spot"] else None
            )
            spot_str = f"${spot_total:,.0f}" if spot_total else "N/A"
            print(f"{inst:<15} ${od_total:>10,.0f} {spot_str:>12}")
        else:
            print(f"{inst:<15} {'Benchmark needed':>25}")

    print("\n" + "=" * 100)
    print("Notes:")
    print("  - g7e instances use RTX PRO Server 6000 GPU (96GB VRAM)")
    print("  - g7e benchmark (2026-05-23): ~2x g6e throughput, confirmed with 2 POD5 test files")
    print("  - g7e Spot availability may be limited — On-Demand fallback recommended")
    print("  - Spot prices fluctuate; values shown are latest at query time")
    print("  - SUP model factor of 3x is approximate; actual ratio varies by GPU architecture")
    print("  - Pipeline runtime includes data staging overhead (~5-10 min)")
    print("  - Cross-region data transfer not included (add ~$20 for 1TB from us-east-1)")


if __name__ == "__main__":
    main()
