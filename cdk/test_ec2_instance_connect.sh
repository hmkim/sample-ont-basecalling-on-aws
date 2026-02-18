#!/bin/bash

#==============================================================================
# test_ec2_instance_connect.sh
#==============================================================================
#
# DESCRIPTION:
#   This script launches an EC2 instance using the ONT Basecalling launch template
#   and tests connectivity via the EC2 Instance Connect Endpoint. It's designed
#   to verify that the EC2 Instance Connect configuration is working properly
#   before running AWS Batch jobs.
#
# USAGE:
#   ./test_ec2_instance_connect.sh [instance-type]
#
# ARGUMENTS:
#   instance-type    Optional. The EC2 instance type to launch.
#                    Default: m4.4xlarge (same as AWS Batch uses)
#
# EXAMPLES:
#   ./test_ec2_instance_connect.sh
#   ./test_ec2_instance_connect.sh t3.medium
#
# PREREQUISITES:
#   - AWS CLI must be installed and configured with appropriate permissions
#   - The ONT Basecalling CDK stack must be deployed
#   - jq must be installed (brew install jq)
#
# NOTES:
#   - The script will launch an EC2 instance in the private subnet
#   - It will use the same security group and IAM role as AWS Batch
#   - The instance will be tagged with Name=ONTBasecallingTestInstance
#   - The script will wait for the instance to be ready and then provide
#     instructions for connecting via EC2 Instance Connect
#   - Remember to terminate the instance when done testing to avoid charges
#
#==============================================================================

set -e  # Exit immediately if a command exits with a non-zero status

# Set default instance type if not provided
INSTANCE_TYPE=${1:-"m4.4xlarge"}

echo "=== ONT Basecalling EC2 Instance Connect Test ==="
echo "This script will launch an EC2 instance to test EC2 Instance Connect."
echo "Instance type: $INSTANCE_TYPE"
echo

# Get the launch template ID
echo "Getting launch template ID..."
LAUNCH_TEMPLATE_ID=$(aws ec2 describe-launch-templates \
  --filters "Name=launch-template-name,Values=NextflowOntBasecallingLaunchTemplate" \
  --query "LaunchTemplates[0].LaunchTemplateId" \
  --output text)

if [ -z "$LAUNCH_TEMPLATE_ID" ]; then
  echo "ERROR: Launch template not found. Make sure the CDK stack is deployed."
  exit 1
fi
echo "Launch template ID: $LAUNCH_TEMPLATE_ID"

# Get the private subnet ID where the EC2 Instance Connect Endpoint is located
echo "Getting private subnet ID..."
SUBNET_ID=$(aws ec2 describe-subnets \
  --filters "Name=tag:aws-cdk:subnet-type,Values=Private" \
  --query "Subnets[0].SubnetId" \
  --output text)

if [ -z "$SUBNET_ID" ]; then
  echo "ERROR: Private subnet not found. Make sure the CDK stack is deployed."
  exit 1
fi
echo "Subnet ID: $SUBNET_ID"

# Get the security group ID for the batch security group
echo "Getting security group ID..."
SECURITY_GROUP_ID=$(aws ec2 describe-security-groups \
  --filters "Name=group-name,Values=*BatchSecurityGroup*" \
  --query "SecurityGroups[0].GroupId" \
  --output text)

if [ -z "$SECURITY_GROUP_ID" ]; then
  echo "ERROR: Security group not found. Make sure the CDK stack is deployed."
  exit 1
fi
echo "Security group ID: $SECURITY_GROUP_ID"

# Get the instance profile ARN
echo "Getting instance profile ARN..."
INSTANCE_PROFILE_ARN=$(aws iam get-instance-profile \
  --instance-profile-name ONTBasecallingAWSBatchEC2InstanceProfile \
  --query "InstanceProfile.Arn" \
  --output text)

if [ -z "$INSTANCE_PROFILE_ARN" ]; then
  echo "ERROR: Instance profile not found. Make sure the CDK stack is deployed."
  exit 1
fi
echo "Instance profile ARN: $INSTANCE_PROFILE_ARN"

# Get the latest Amazon ECS-optimized Amazon Linux 2 AMI ID
echo "Getting latest ECS-optimized AMI ID..."
AMI_ID=$(aws ssm get-parameter \
  --name /aws/service/ecs/optimized-ami/amazon-linux-2/recommended \
  --query "Parameter.Value" \
  --output text | jq -r .image_id)

if [ -z "$AMI_ID" ]; then
  echo "ERROR: Could not get AMI ID."
  exit 1
fi
echo "AMI ID: $AMI_ID"

# Check if the EC2 Instance Connect Endpoint exists
echo "Checking EC2 Instance Connect Endpoint..."
EICE_ID=$(aws ec2 describe-instance-connect-endpoints \
  --filters "Name=tag:Name,Values=ONTBasecallingEC2InstanceConnectEndpoint" \
  --query "InstanceConnectEndpoints[0].InstanceConnectEndpointId" \
  --output text)

if [ -z "$EICE_ID" ] || [ "$EICE_ID" == "None" ]; then
  echo "WARNING: EC2 Instance Connect Endpoint not found. You may not be able to connect to the instance."
else
  echo "EC2 Instance Connect Endpoint ID: $EICE_ID"
fi

# Launch the EC2 instance
echo
echo "Launching EC2 instance..."
INSTANCE_ID=$(aws ec2 run-instances \
  --image-id "$AMI_ID" \
  --launch-template LaunchTemplateId="$LAUNCH_TEMPLATE_ID" \
  --subnet-id "$SUBNET_ID" \
  --security-group-ids "$SECURITY_GROUP_ID" \
  --iam-instance-profile Arn="$INSTANCE_PROFILE_ARN" \
  --tag-specifications 'ResourceType=instance,Tags=[{Key=Name,Value=ONTBasecallingTestInstance}]' \
  --instance-type $INSTANCE_TYPE \
  --query "Instances[0].InstanceId" \
  --output text)

if [ -z "$INSTANCE_ID" ]; then
  echo "ERROR: Failed to launch instance."
  exit 1
fi
echo "Instance ID: $INSTANCE_ID"

# Wait for the instance to be running
echo "Waiting for instance to be in running state..."
aws ec2 wait instance-running --instance-ids "$INSTANCE_ID"
echo "Instance is now running."

# Wait a bit more for the instance to initialize
echo "Waiting for instance to initialize (60 seconds)..."
sleep 60

# Get instance details
INSTANCE_PRIVATE_IP=$(aws ec2 describe-instances \
  --instance-ids "$INSTANCE_ID" \
  --query "Reservations[0].Instances[0].PrivateIpAddress" \
  --output text)

echo
echo "=== Instance Details ==="
echo "Instance ID: $INSTANCE_ID"
echo "Private IP: $INSTANCE_PRIVATE_IP"
echo

# Provide instructions for connecting to the instance
echo "=== Connection Instructions ==="
if [ -n "$EICE_ID" ] && [ "$EICE_ID" != "None" ]; then
  echo "To connect to the instance using the EC2 Instance Connect Endpoint:"
  echo "1. Using AWS CLI:"
  echo "   aws ec2-instance-connect ssh --instance-id $INSTANCE_ID --os-user ec2-user --connection-type eice"
  echo
  echo "2. Using AWS Management Console:"
  echo "   a. Go to EC2 > Instances"
  echo "   b. Select instance $INSTANCE_ID"
  echo "   c. Click 'Connect'"
  echo "   d. Select 'EC2 Instance Connect Endpoint'"
  echo "   e. Select endpoint $EICE_ID"
  echo "   f. Click 'Connect'"
else
  echo "EC2 Instance Connect Endpoint not found. You may need to connect using other methods."
fi

echo
echo "=== Cleanup Instructions ==="
echo "To terminate the instance when done testing:"
echo "aws ec2 terminate-instances --instance-ids $INSTANCE_ID"
echo
echo "Script completed successfully."
