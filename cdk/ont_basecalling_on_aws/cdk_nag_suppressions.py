#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
CDK-nag suppressions for the ONT Basecalling on AWS project.

This module contains functions to apply suppressions to CDK-nag findings.
Each function documents the justification for the suppression.
"""

from aws_cdk import Stack
from cdk_nag import NagSuppressions


def apply_suppressions(stack: Stack) -> None:
    """
    Apply all CDK-nag suppressions to the stack.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    suppress_aws_managed_policies(stack)
    suppress_wildcard_permissions(stack)
    suppress_cloudtrail_log_bucket(stack)
    suppress_access_log_bucket(stack)
    suppress_provider_lambda_runtime(stack)
    suppress_vpc_endpoint_security_groups(stack)


def suppress_aws_managed_policies(stack: Stack) -> None:
    """
    Suppress warnings about using AWS managed policies.

    Justification: For this example implementation, we accept AWS managed policies
    as they provide the necessary permissions for the services to function properly.
    In a production environment, these might be replaced with more restrictive custom policies.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    # Specific suppressions for individual resources if needed
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Batch/AWS Batch EC2 instance role/Resource",
            "/ONTBasecallingOnAWS/Batch/EC2 Spot fleet role/Resource",
            "/ONTBasecallingOnAWS/Docker/ONT Basecalling Copy Image Lambda Function Provider/framework-onEvent/ServiceRole/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM4",
                "reason": "For this example implementation we accept AWS managed policies.",
            }
        ],
    )

    # Suppress Lambda runtime version warning for Provider framework function
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/ONT Basecalling Copy Image Lambda Function Provider/framework-onEvent/Resource",
        ],
        [
            {
                "id": "AwsSolutions-L1",
                "reason": "The Provider construct's internal framework Lambda runtime is managed by CDK and will be updated with CDK upgrades.",
            }
        ],
    )


def suppress_wildcard_permissions(stack: Stack) -> None:
    """
    Suppress warnings about wildcard permissions in IAM policies.

    Justification: Some wildcard permissions are necessary for the Lambda function
    to work properly with CloudWatch Logs. We've scoped these as tightly as possible
    while still allowing the function to operate.

    For S3 permissions, the wildcard is necessary to allow the Nextflow workflow to
    access all objects within the S3 bucket for input and output data.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/Copy Docker Image Lambda Role/DefaultPolicy/Resource",
            "/ONTBasecallingOnAWS/Docker/ONT Basecalling Copy Image Lambda Function Provider/framework-onEvent/ServiceRole/DefaultPolicy/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "Limited wildcards are necessary for CloudWatch Logs functionality. "
                "Lambda requires dynamic log group/stream creation with patterns that can't be known in advance. "
                "We've restricted the scope to only the specific function's log groups using the CDK naming pattern "
                "and only the minimum required actions (CreateLogGroup, CreateLogStream, PutLogEvents). "
                "This follows AWS best practices for Lambda logging permissions.",
            }
        ],
    )

    # Add suppressions for S3 wildcard permissions in the AWS Batch EC2 instance role
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Batch/AWS Batch EC2 instance role/DefaultPolicy/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "S3 wildcard permissions (s3:*) are necessary for the Nextflow workflow to access all "
                "required operations on the S3 bucket. The resource scope is limited to only the specific "
                "S3 bucket used for ONT basecalling data. In a production environment, these permissions "
                "could be further restricted to specific S3 actions based on detailed access patterns.",
            }
        ],
    )

    # Add suppressions for S3 Batch Operations Role wildcard permissions
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Storage/S3 Batch Operations Role/DefaultPolicy/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "S3 wildcard permissions are necessary for S3 Batch Operations to copy files from the "
                "ONT open data bucket to the destination bucket. The wildcards are scoped to specific buckets "
                "and prefixes: ont-open-data/* (source), ont-basecalling bucket/* (destination), and specific "
                "prefixes for manifests and reports. This is the standard pattern for S3 Batch Operations jobs.",
            }
        ],
    )

    # Add suppressions for Lambda execution role wildcard permissions
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Storage/LambdaExecutionRole/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "Lambda requires wildcard permissions for CloudWatch log streams and S3 object access. "
                "The CloudWatch permissions are scoped to the specific Lambda function's log group. "
                "The S3 permissions are scoped to specific buckets and prefixes for the ONT data copying operation.",
            }
        ],
    )


def suppress_cloudtrail_log_bucket(stack: Stack) -> None:
    """
    Suppress warnings for the CloudTrail log bucket.

    Justification: The CloudTrail log bucket cannot have server access logging pointed
    at itself (circular dependency). Enabling access logging on this bucket would require
    yet another bucket, which is unnecessary for a demo project. The bucket is protected
    by encryption, SSL enforcement, and public access blocking.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/CloudTrailAudit/CloudTrail Log Bucket/Resource",
        ],
        [
            {
                "id": "AwsSolutions-S1",
                "reason": "The CloudTrail log bucket does not need server access logging enabled. "
                "Enabling access logging would require another bucket, creating unnecessary complexity "
                "for a demo project. The bucket is protected by KMS encryption, SSL enforcement, "
                "and public access blocking.",
            }
        ],
    )


def suppress_access_log_bucket(stack: Stack) -> None:
    """
    Suppress warnings for the S3 access log bucket.

    Justification: The access log bucket cannot have server access logging pointed
    at itself (circular dependency). This bucket only stores S3 server access logs
    and is protected by encryption, SSL enforcement, and public access blocking.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Storage/Access Log Bucket/Resource",
        ],
        [
            {
                "id": "AwsSolutions-S1",
                "reason": "The access log bucket cannot have server access logging enabled on itself "
                "(circular dependency). This bucket only stores S3 server access logs and is "
                "protected by S3-managed encryption, SSL enforcement, and public access blocking.",
            }
        ],
    )


def suppress_provider_lambda_runtime(stack: Stack) -> None:
    """
    Suppress AwsSolutions-L1 for CDK Provider framework Lambda functions.

    Justification: The Provider framework's internal Lambda function runtime is managed
    by CDK and cannot be directly controlled. The runtime version is determined by the
    CDK framework version in use.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/ONT Basecalling Copy Image Lambda Function Provider/framework-onEvent/Resource",
        ],
        [
            {
                "id": "AwsSolutions-L1",
                "reason": "The Provider framework's internal Lambda function runtime is managed by CDK "
                "and cannot be directly controlled. The runtime version is determined by the "
                "CDK framework version in use.",
            }
        ],
    )


def suppress_vpc_endpoint_security_groups(stack: Stack) -> None:
    """
    Suppress AwsSolutions-EC23 for VPC endpoint security groups.

    Justification: VPC endpoints automatically create security groups with intrinsic
    function references that CDK Nag cannot validate at synthesis time. These security
    groups are properly configured by AWS and follow security best practices.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Network/VPC/EcrApiEndpoint/SecurityGroup/Resource",
            "/ONTBasecallingOnAWS/Network/VPC/EcrDockerEndpoint/SecurityGroup/Resource",
            "/ONTBasecallingOnAWS/Network/VPC/CloudWatchLogsEndpoint/SecurityGroup/Resource",
        ],
        [
            {
                "id": "AwsSolutions-EC23",
                "reason": "VPC endpoint security groups use intrinsic functions that CDK Nag cannot validate. "
                "These security groups are automatically created by AWS and follow security best practices.",
            }
        ],
    )
