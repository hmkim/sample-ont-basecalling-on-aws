#!/usr/bin/env python
# -*- coding: utf-8 -*-

import boto3
from aws_cdk import (
    aws_ec2 as ec2,
    RemovalPolicy,
    aws_iam as iam,
    aws_batch as batch,
    Stack,
)
from constructs import Construct


class Batch(Construct):

    def is_instance_type_available(self, instance_type: str) -> bool:
        region = Stack.of(self).region
        ec2_client = boto3.client('ec2', region_name=region)
        try:
            response = ec2_client.describe_instance_type_offerings(
                LocationType='region',
                Filters=[{'Name': 'instance-type', 'Values': [instance_type]}]
            )
            return len(response['InstanceTypeOfferings']) > 0
        except Exception:
            return False

    def __init__(self, scope: Construct, construct_id: str, params=None):
        super().__init__(scope, construct_id)

        # EC2 instances role
        instance_role = iam.Role(
            self,
            "AWS Batch EC2 instance role",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonEC2ContainerServiceforEC2Role"
                ),
            ],
        )

        # Add S3 permissions as an inline policy for Nextflow workflow
        instance_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "s3:GetObject",
                    "s3:PutObject",
                    "s3:DeleteObject",
                    "s3:ListBucket",
                    "s3:GetBucketLocation",
                    "s3:ListBucketMultipartUploads",
                    "s3:ListMultipartUploadParts",
                    "s3:AbortMultipartUpload",
                    "s3:CreateMultipartUpload",
                    "s3:CompleteMultipartUpload"
                ],
                resources=[
                    params.storage.s3_bucket.bucket_arn,
                    f"{params.storage.s3_bucket.bucket_arn}/*",
                    "arn:aws:s3:::ont-open-data",
                    "arn:aws:s3:::ont-open-data/*",
                ],
            )
        )

        # Add CloudWatch Logs permissions as an inline policy
        instance_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                    "logs:DescribeLogStreams"
                ],
                resources=[
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/batch/job",
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/batch/job:log-stream:*",
                ],
            )
        )

        # Add EC2 Instance Connect permissions
        instance_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "ec2-instance-connect:SendSSHPublicKey",
                ],
                resources=[
                    f"arn:aws:ec2:{Stack.of(self).region}:{Stack.of(self).account}:instance/*"
                ],
                conditions={
                    "StringEquals": {
                        "aws:ResourceTag/aws:ec2:fleet-id": "${aws:PrincipalTag/aws:ec2:fleet-id}"
                    }
                },
            )
        )
        instance_role.apply_removal_policy(RemovalPolicy.DESTROY)

        spot_fleet_role = iam.Role(
            self,
            "EC2 Spot fleet role",
            assumed_by=iam.ServicePrincipal("spotfleet.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonEC2SpotFleetTaggingRole"
                )
            ],
        )
        spot_fleet_role.apply_removal_policy(RemovalPolicy.DESTROY)

        # MIME multipart UserData script for EC2 Instance Connect
        user_data = """MIME-Version: 1.0
Content-Type: multipart/mixed; boundary="==MYBOUNDARY=="

--==MYBOUNDARY==
Content-Type: text/x-shellscript; charset="us-ascii"

#!/bin/bash
# Install EC2 Instance Connect
yum install -y ec2-instance-connect

# Restart SSH daemon to ensure the configuration is applied
systemctl restart sshd

# Verify that EC2 Instance Connect is properly configured
if grep -q "AuthorizedKeysCommand /opt/aws/bin/eic_run_authorized_keys" /etc/ssh/sshd_config; then
  echo "EC2 Instance Connect successfully configured"
else
  echo "WARNING: EC2 Instance Connect configuration not found in sshd_config"
fi

--==MYBOUNDARY==--
"""

        # UserData script to partition EBS volume for non-GPU instances
        # Creates a 200GB partition from the 250GB EBS volume and mounts it at /instance_store
        user_data_cpu_instance = user_data.rstrip('\n--==MYBOUNDARY==--\n') + """

# Get the root device and its partition
ROOT_DEVICE=/dev/xvda
ROOT_PART=${ROOT_DEVICE}1

# Grow the existing root partition to 50GB
growpart ${ROOT_DEVICE} 1 || true
xfs_growfs / || resize2fs ${ROOT_PART} || true

# Create a second partition using the remaining space
DATA_PART=${ROOT_DEVICE}2
if [ ! -b ${DATA_PART} ]; then
  echo '+' | sfdisk --no-reread -a ${ROOT_DEVICE} -N 2 2>/dev/null || \
    parted -s ${ROOT_DEVICE} mkpart primary xfs 50GiB 100%
  partprobe ${ROOT_DEVICE}
  sleep 2
fi

# Format and mount the data partition at /instance_store
mkfs -t xfs ${DATA_PART}
mkdir -p /instance_store
mount ${DATA_PART} /instance_store
chmod 777 /instance_store

--==MYBOUNDARY==--
"""

        # Launch templates for EC2 instances
        launch_template_nextflow_ont_basecalling = ec2.LaunchTemplate(
            self,
            "Nextflow launch template",
            launch_template_name="NextflowOntBasecallingLaunchTemplate",
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/xvda",
                    volume=ec2.BlockDeviceVolume.ebs(
                        250, volume_type=ec2.EbsDeviceVolumeType.GP3
                    ),
                )
            ],
            user_data=ec2.UserData.custom(user_data_cpu_instance)
        )
        launch_template_nextflow_ont_basecalling.apply_removal_policy(
            RemovalPolicy.DESTROY
        )

        # UserData script to make instance storage on G instances available as tmp
        user_data_g_instance = user_data.rstrip('\n--==MYBOUNDARY==--\n') + """

# Install cryptsetup for LUKS encryption
yum install -y cryptsetup

# Generate a random encryption key file
dd if=/dev/urandom of=/root/.luks_key bs=32 count=1
chmod 600 /root/.luks_key

# Encrypt instance storage with LUKS
cryptsetup luksFormat --batch-mode /dev/nvme1n1 /root/.luks_key
cryptsetup luksOpen --key-file /root/.luks_key /dev/nvme1n1 encrypted_instance_store

# Wipe the key file
shred -u /root/.luks_key

# Format and mount device
mkfs -t xfs /dev/mapper/encrypted_instance_store
mkdir -p /instance_store
mount /dev/mapper/encrypted_instance_store /instance_store
chmod 777 /instance_store

if mountpoint -q /instance_store; then
  echo "SUCCESS: Instance store mounted at /instance_store"
else
  echo "ERROR: Failed to mount instance store at /instance_store"
fi

--==MYBOUNDARY==--
"""

        launch_template_nextflow_ont_basecalling_g_instance = ec2.LaunchTemplate(
            self,
            "Nextflow instance storage launch template for G instances",
            launch_template_name="NextflowOntBasecallingGInstanceStorageLaunchTemplate",
            user_data=ec2.UserData.custom(user_data_g_instance),
            block_devices = [
                ec2.BlockDevice(
                    device_name="/dev/xvda",
                    volume=ec2.BlockDeviceVolume.ebs(
                        50, volume_type=ec2.EbsDeviceVolumeType.GP3
                    ),
                )
            ]
        )
        launch_template_nextflow_ont_basecalling_g_instance.apply_removal_policy(
            RemovalPolicy.DESTROY
        )

        # UserData script to make instance storage on P instances available as tmp
        user_data_p_instance = user_data.rstrip('\n--==MYBOUNDARY==--\n') + """

# Install mdadm and cryptsetup
yum install -y mdadm cryptsetup

# Create RAID 0 array using all 8 volumes
mdadm --create /dev/md0 --level=0 --name=MY_RAID --raid-devices=8 /dev/nvme1n1 /dev/nvme2n1 /dev/nvme3n1 /dev/nvme4n1 /dev/nvme5n1 /dev/nvme6n1 /dev/nvme7n1 /dev/nvme8n1

# Generate a random encryption key file
dd if=/dev/urandom of=/root/.luks_key bs=32 count=1
chmod 600 /root/.luks_key

# Encrypt the RAID device with LUKS
cryptsetup luksFormat --batch-mode /dev/md0 /root/.luks_key
cryptsetup luksOpen --key-file /root/.luks_key /dev/md0 encrypted_instance_store

# Wipe the key file
shred -u /root/.luks_key

# Format and mount device
mkfs -t xfs /dev/mapper/encrypted_instance_store
mkdir -p /instance_store
mount /dev/mapper/encrypted_instance_store /instance_store
chmod 777 /instance_store

if mountpoint -q /instance_store; then
  echo "SUCCESS: Instance store mounted at /instance_store"
else
  echo "ERROR: Failed to mount instance store at /instance_store"
fi

--==MYBOUNDARY==--
"""

        launch_template_nextflow_ont_basecalling_p_instance = ec2.LaunchTemplate(
            self,
            "Nextflow instance storage launch template for P instances",
            launch_template_name="NextflowOntBasecallingPInstanceStorageLaunchTemplate",
            user_data=ec2.UserData.custom(user_data_p_instance),
            block_devices=[
                ec2.BlockDevice(
                    device_name="/dev/xvda",
                    volume=ec2.BlockDeviceVolume.ebs(
                        50, volume_type=ec2.EbsDeviceVolumeType.GP3
                    )
                )
            ]
        )
        launch_template_nextflow_ont_basecalling_p_instance.apply_removal_policy(
            RemovalPolicy.DESTROY
        )


        # Use escape hatch to add capacity reservation and instance market options for P5 only
        launch_template_nextflow_ont_basecalling_p_instance_capacity_block = None
        if params.capacity_reservation_id:
            launch_template_nextflow_ont_basecalling_p_instance_capacity_block = ec2.LaunchTemplate(
                self,
                "Nextflow instance storage launch template for P instances",
                launch_template_name="NextflowOntBasecallingPInstanceStorageLaunchTemplate",
                user_data=ec2.UserData.custom(user_data_p_instance),
                block_devices=[
                    ec2.BlockDevice(
                        device_name="/dev/xvda",
                        volume=ec2.BlockDeviceVolume.ebs(
                            50, volume_type=ec2.EbsDeviceVolumeType.GP3
                        )
                    )
                ]
            )
            launch_template_nextflow_ont_basecalling_p_instance_capacity_block.apply_removal_policy(
                RemovalPolicy.DESTROY
            )
            cfn_launch_template = launch_template_nextflow_ont_basecalling_p_instance_capacity_block.node.default_child
            cfn_launch_template.add_property_override(
                "LaunchTemplateData.CapacityReservationSpecification",
                {
                    "CapacityReservationTarget": {
                        "CapacityReservationId": params.capacity_reservation_id
                    }
                }
            )
            cfn_launch_template.add_property_override(
                "LaunchTemplateData.InstanceMarketOptions",
                {
                    "MarketType": "capacity-block"
                }
            )

        batch_compute_environment_config = {
            "split-pod5": {
                "is_spot": False,
                "use_optimal_instance_classes": False,
                "min_vcpus": 0,
                "max_vcpus": 512,
                "instance_types": [ec2.InstanceType("m5.large")],
                "launch_template": launch_template_nextflow_ont_basecalling,
                "spot_fleet_role": None,
            },
            "split-pod5-spot": {
                "is_spot": True,
                "use_optimal_instance_classes": False,
                "min_vcpus": 0,
                "max_vcpus": 512,
                "instance_types": [ec2.InstanceType("m5.large")],
                "launch_template": launch_template_nextflow_ont_basecalling,
                "spot_fleet_role": spot_fleet_role,
            },
            "cpu": {
                "is_spot": False,
                "use_optimal_instance_classes": True,
                "min_vcpus": 0,
                "max_vcpus": 512,
                "instance_types": [],
                "launch_template": launch_template_nextflow_ont_basecalling,
                "spot_fleet_role": None,
            },
            "cpu-spot": {
                "is_spot": True,
                "use_optimal_instance_classes": True,
                "min_vcpus": 0,
                "max_vcpus": 512,
                "instance_types": [],
                "launch_template": launch_template_nextflow_ont_basecalling,
                "spot_fleet_role": spot_fleet_role,
            },
        }

        gpu_g_instances = {
            "g4": "g4dn.xlarge",
            "g5": "g5.xlarge",
            "g6": "g6e.xlarge",
            "g7": "g7e.2xlarge",
        }

        for instance_key, instance_type in gpu_g_instances.items():
            if self.is_instance_type_available(instance_type):
                batch_compute_environment_config[instance_key] = {
                        "is_spot": False,
                        "use_optimal_instance_classes": False,
                        "min_vcpus": 0,
                        "max_vcpus": 256,
                        "instance_types": [ec2.InstanceType(instance_type)],
                        "launch_template":launch_template_nextflow_ont_basecalling_g_instance,
                        "spot_fleet_role": None
                }

                batch_compute_environment_config[f"{instance_key}-spot"] = {
                    "is_spot": True,
                    "use_optimal_instance_classes": False,
                    "min_vcpus": 0,
                    "max_vcpus": 256,
                    "instance_types": [ec2.InstanceType(instance_type)],
                    "launch_template": launch_template_nextflow_ont_basecalling_g_instance,
                    "spot_fleet_role": spot_fleet_role
                }

        gpu_p_instances = {
            "p4": "p4d.24xlarge",
            "p5": "p5.48xlarge",
        }

        for instance_key, instance_type in gpu_p_instances.items():
            if self.is_instance_type_available(instance_type):
                vpc_subnets = None
                launch_template = launch_template_nextflow_ont_basecalling_p_instance
                min_vcpus = 0

                # Apply capacity block specific config only to P5 instances
                if instance_key == "p5" and params.capacity_reservation_id:
                    vpc_subnets = ec2.SubnetSelection(
                        availability_zones=[params.capacity_reservation_az],
                        subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
                    )
                    launch_template = launch_template_nextflow_ont_basecalling_p_instance_capacity_block
                    min_vcpus = 192

                batch_compute_environment_config[instance_key] = {
                        "is_spot": False,
                        "use_optimal_instance_classes": False,
                        "min_vcpus": min_vcpus,
                        "max_vcpus": 192,
                        "vpc_subnets": vpc_subnets,
                        "instance_types": [ec2.InstanceType(instance_type)],
                        "launch_template": launch_template,
                        "spot_fleet_role": None
                }

                # compute environment will be invalid if BEST_FIT_PROGRESSIVE (default) is used
                # as AWS Batch cannot use multiple instance types with Capacity Block reservation
                if instance_key == "p5" and params.capacity_reservation_id:
                    batch_compute_environment_config[instance_key]["allocation_strategy"] = batch.AllocationStrategy.BEST_FIT

                # Only create spot instance compute environment if not using capacity reservation for P5
                if not (instance_key == "p5" and params.capacity_reservation_id):
                    batch_compute_environment_config[f"{instance_key}-spot"] = {
                        "is_spot": True,
                        "use_optimal_instance_classes": False,
                        "min_vcpus": 0,
                        "max_vcpus": 192,
                        "instance_types": [ec2.InstanceType(instance_type)],
                        "launch_template": launch_template_nextflow_ont_basecalling_p_instance,
                        "spot_fleet_role": spot_fleet_role
                    }

        # AWS Batch Compute Environments
        batch_compute_environments = {}
        for ce_cfg_key in batch_compute_environment_config.keys():
            ce_cfg = batch_compute_environment_config[ce_cfg_key]

            ce_kwargs = dict(
                vpc=params.network.vpc,
                compute_environment_name=f"ont-basecalling-{ce_cfg_key}-ce",
                enabled=True,
                use_optimal_instance_classes=ce_cfg["use_optimal_instance_classes"],
                minv_cpus=ce_cfg["min_vcpus"],
                maxv_cpus=ce_cfg["max_vcpus"],
                vpc_subnets=ce_cfg.get("vpc_subnets", ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS)),
                security_groups=[params.ec2_instance_connect.batch_security_group],
                instance_role=instance_role,
                allocation_strategy=ce_cfg.get("allocation_strategy", batch.AllocationStrategy.BEST_FIT_PROGRESSIVE),
                launch_template=ce_cfg["launch_template"],
                spot=ce_cfg["is_spot"],
                spot_fleet_role=ce_cfg["spot_fleet_role"],
            )
            if ce_cfg["instance_types"]:
                ce_kwargs["instance_types"] = ce_cfg["instance_types"]

            batch_compute_environments[ce_cfg_key] = (
                batch.ManagedEc2EcsComputeEnvironment(
                    self,
                    f"AWS Batch compute environment {ce_cfg_key.upper()}",
                    **ce_kwargs,
                )
            )
            batch_compute_environments[ce_cfg_key].apply_removal_policy(
                RemovalPolicy.DESTROY
            )

            # Use escape hatch to modify the underlying CloudFormation resource
            # to use $Latest version of the launch template
            cfn_compute_env = batch_compute_environments[ce_cfg_key].node.default_child
            cfn_compute_env.add_property_override(
                "ComputeResources.LaunchTemplate.Version", "$Latest"
            )

        batch_job_queues = {}
        for ce_key in batch_compute_environments.keys():
            ce_cfg = batch_compute_environment_config[ce_key]
            batch_job_queues[ce_key] = batch.JobQueue(
                self,
                f"AWS Batch job queue {ce_key.upper()}",
                job_queue_name=f"ont-basecalling-{ce_key}-q",
                priority=1,
                compute_environments=[
                    batch.OrderedComputeEnvironment(
                        compute_environment=batch_compute_environments[ce_key], order=1
                    )
                ],
            )
            batch_job_queues[ce_key].apply_removal_policy(RemovalPolicy.DESTROY)
