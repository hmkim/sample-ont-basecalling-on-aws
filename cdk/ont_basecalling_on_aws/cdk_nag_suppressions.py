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
    suppress_codebuild_docker(stack)


def suppress_aws_managed_policies(stack: Stack) -> None:
    """
    Suppress warnings about using AWS managed policies.

    Justification: For this example implementation, we accept AWS managed policies
    as they provide the necessary permissions for the services to function properly.
    In a production environment, these might be replaced with more restrictive custom policies.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Batch/AWS Batch EC2 instance role/Resource",
            "/ONTBasecallingOnAWS/Batch/EC2 Spot fleet role/Resource",
            "/ONTBasecallingOnAWS/Docker/Docker Build Trigger Provider/framework-onEvent/ServiceRole/Resource",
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
            "/ONTBasecallingOnAWS/Docker/Docker Build Trigger Provider/framework-onEvent/Resource",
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

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/CodeBuild Trigger Lambda Role/DefaultPolicy/Resource",
            "/ONTBasecallingOnAWS/Docker/Docker Build Trigger Provider/framework-onEvent/ServiceRole/DefaultPolicy/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "Limited wildcards are necessary for CloudWatch Logs and S3 asset access. "
                "Lambda and CodeBuild require dynamic log group/stream creation. "
                "S3 asset access is scoped to CDK-managed asset buckets.",
            }
        ],
    )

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
                "S3 bucket used for ONT basecalling data.",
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

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/Docker Build Trigger Provider/framework-onEvent/Resource",
        ],
        [
            {
                "id": "AwsSolutions-L1",
                "reason": "The Provider framework's internal Lambda function runtime is managed by CDK "
                "and cannot be directly controlled.",
            }
        ],
    )


def suppress_vpc_endpoint_security_groups(stack: Stack) -> None:
    """
    Suppress AwsSolutions-EC23 for VPC endpoint security groups.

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


def suppress_codebuild_docker(stack: Stack) -> None:
    """
    Suppress CDK-nag findings for the CodeBuild Docker build infrastructure.

    Args:
        stack: The CDK stack to apply suppressions to
    """
    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/Docker Build Project/Resource",
        ],
        [
            {
                "id": "AwsSolutions-CB3",
                "reason": "Privileged mode is required for Docker-in-Docker builds in CodeBuild.",
            },
            {
                "id": "AwsSolutions-CB4",
                "reason": "KMS encryption for CodeBuild is not required for this build project "
                "as it only builds open-source Docker images with no sensitive data.",
            },
        ],
    )

    NagSuppressions.add_resource_suppressions_by_path(
        stack,
        [
            "/ONTBasecallingOnAWS/Docker/CodeBuild Docker Build Role/DefaultPolicy/Resource",
        ],
        [
            {
                "id": "AwsSolutions-IAM5",
                "reason": "CodeBuild role requires ecr:GetAuthorizationToken with wildcard resource "
                "as it is a global operation. S3 asset read permissions are CDK-managed.",
            }
        ],
    )
