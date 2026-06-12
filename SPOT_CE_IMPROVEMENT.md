# AWS Batch Compute Environment — Spot Improvement Proposals

## Spot Placement Score Analysis (ap-northeast-2, 2026-05-23)

Spot Placement Score ranges from 1 (lowest) to 10 (highest).

### g7e.2xlarge

| Region | AZ | Score | Assessment |
|--------|-----|-------|------------|
| ap-northeast-2 | apne2-az1 | **1** | Very low |
| ap-northeast-2 | apne2-az2 | **1** | Very low |
| us-east-1 | use1-az2, az6 | 1 | Very low |
| us-west-2 | usw2-az1~4 | 1 | Very low |
| ap-northeast-1 | apne1-az1, az4 | 1 | Very low |

**Conclusion: g7e.2xlarge Spot Score = 1 globally.** The Spot pool is nearly nonexistent — this is not specific to ap-northeast-2. g7e Spot is globally scarce.

### g6e.xlarge (11 instances)

| Region | AZ | Score |
|--------|-----|-------|
| ap-northeast-2 | apne2-az1 | **2** |
| ap-northeast-2 | apne2-az2 | **3** |
| us-east-1 | use1-az2, az6 | 3 |
| ap-northeast-1 | apne1-az1, az4 | 3 |

**Conclusion: g6e.xlarge 11-instance Score = 2–3 (low).** This explains why only 4–7 instances were acquired simultaneously. Score 3 means "low likelihood of fulfillment" — acquiring all 11 at once is unlikely.

---

## Current Configuration (Issues Identified)

```python
# Current GPU Spot CE — batch.py line 376-396
batch_compute_environment_config[f"{instance_key}-spot"] = {
    "is_spot": True,
    "use_optimal_instance_classes": False,
    "min_vcpus": 0,                                    # ← Cold start from zero
    "max_vcpus": 256,
    "instance_types": [ec2.InstanceType(instance_type)],  # ← Single instance type only
    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
    "spot_fleet_role": spot_fleet_role
}

# allocation_strategy: BEST_FIT_PROGRESSIVE (default)
# → Progressive scaling only, not aggressive
```

**Problems:**
1. `min_vcpus=0` → All requests cold start; Spot allocation takes time
2. Single instance type → No Spot pool diversity; capacity acquisition limited
3. `BEST_FIT_PROGRESSIVE` → Optimizes cost, deprioritizes speed/availability

---

## Option A — Multi-Instance + SPOT_CAPACITY_OPTIMIZED

```python
batch_compute_environment_config["g6-spot"] = {
    "is_spot": True,
    "use_optimal_instance_classes": False,
    "min_vcpus": 0,
    "max_vcpus": 256,
    "instance_types": [
        ec2.InstanceType("g6e.xlarge"),     # 4 vCPU, 1 GPU, 32GB
        ec2.InstanceType("g6e.2xlarge"),    # 8 vCPU, 1 GPU, 64GB (same GPU, larger pool)
    ],
    "allocation_strategy": batch.AllocationStrategy.SPOT_CAPACITY_OPTIMIZED,
    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
    "spot_fleet_role": spot_fleet_role
}
```

**Effect:**
- `SPOT_CAPACITY_OPTIMIZED`: Prioritizes pools with lower interruption probability
- Multiple instance types: if g6e.xlarge is scarce, g6e.2xlarge provides additional pool (same GPU, same performance)
- More diverse Spot pools → higher concurrent acquisition

---

## Option B — Warm Pool (Fast Start, Ongoing Cost)

```python
batch_compute_environment_config["g6-spot"] = {
    "is_spot": True,
    "use_optimal_instance_classes": False,
    "min_vcpus": 20,                        # ← Keep 5× g6e.xlarge (4 vCPU) warm
    "max_vcpus": 256,
    "instance_types": [
        ec2.InstanceType("g6e.xlarge"),
        ec2.InstanceType("g6e.2xlarge"),
    ],
    "allocation_strategy": batch.AllocationStrategy.SPOT_CAPACITY_OPTIMIZED,
    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
    "spot_fleet_role": spot_fleet_role
}
```

**Effect:**
- 5 instances always ready → jobs start immediately (no cold start)
- Remaining instances acquired from Spot on demand
- **Cost**: g6e.xlarge Spot $0.666/hr × 5 = **$3.33/hr always-on cost** (even when idle)

---

## Option C — Mixed-Instance Job Queue (Recommended)

```python
# CE1: g6e Spot (cost-efficient when capacity available)
batch_compute_environment_config["g6-spot"] = {
    "is_spot": True,
    "min_vcpus": 0,
    "max_vcpus": 256,
    "instance_types": [
        ec2.InstanceType("g6e.xlarge"),
        ec2.InstanceType("g6e.2xlarge"),
    ],
    "allocation_strategy": batch.AllocationStrategy.SPOT_CAPACITY_OPTIMIZED,
    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
    "spot_fleet_role": spot_fleet_role
}

# CE2: g7e On-Demand (guaranteed start, highest throughput)
batch_compute_environment_config["g7"] = {
    "is_spot": False,
    "min_vcpus": 0,
    "max_vcpus": 256,
    "instance_types": [ec2.InstanceType("g7e.2xlarge")],
    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
}

# Job Queue: g6e Spot first, fallback to g7e On-Demand
batch_job_queues["gpu-mixed"] = batch.JobQueue(
    self,
    "GPU Mixed Queue",
    job_queue_name="ont-basecalling-gpu-mixed-q",
    priority=1,
    compute_environments=[
        batch.OrderedComputeEnvironment(
            compute_environment=batch_compute_environments["g6-spot"],
            order=1   # Priority 1: g6e Spot (cheapest)
        ),
        batch.OrderedComputeEnvironment(
            compute_environment=batch_compute_environments["g7"],
            order=2   # Fallback: g7e On-Demand (guaranteed)
        ),
    ],
)
```

**Effect:**
- When Spot available: runs on g6e Spot at lowest cost
- When Spot scarce: automatically falls back to g7e On-Demand (no wait time)
- Fundamentally resolves the "10 hours waiting out of 12 hours" issue

---

## Comparison Summary

| Criteria | Current | Option A | Option B | Option C (Recommended) |
|----------|---------|----------|----------|------------------------|
| Concurrent instances | 4–7 | 8–11 | 5 immediate + α | All immediate |
| Spot pool diversity | Single | Diversified | Diversified + warm | Diversified + OD fallback |
| Wait time | Hours | Reduced | Greatly reduced | **Near zero** |
| Additional cost | None | None | $3.33/hr always-on | OD usage only |
| Config complexity | Simple | Low | Medium | Medium |
| Resolves 12hr issue | ✗ | Partial | Partial | **Yes** |

---

## Recommendation

For the observed scenario (110G SUP model, 4–7 concurrent instances, $30/12hr):

**Option C is the recommended approach.** It uses Spot when available for cost savings and automatically falls back to On-Demand when Spot capacity is insufficient, eliminating idle wait time entirely.

Additionally, regardless of which option is chosen:
- Switch from `BEST_FIT_PROGRESSIVE` to `SPOT_CAPACITY_OPTIMIZED`
- Add g6e.2xlarge alongside g6e.xlarge for pool diversification
- g7e.2xlarge should be used On-Demand only (Spot Score = 1 globally)
