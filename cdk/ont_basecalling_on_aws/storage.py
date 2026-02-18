#!/usr/bin/env python
# -*- coding: utf-8 -*-

import os.path

import aws_cdk as cdk
from aws_cdk import aws_s3 as s3, aws_ssm as ssm, aws_iam as iam, aws_lambda as _lambda, RemovalPolicy, Duration
from constructs import Construct

dirname = os.path.dirname(__file__)


class Storage(Construct):

    def __init__(self, scope: Construct, construct_id: str, params=None):
        super().__init__(scope, construct_id)

        region = cdk.Stack.of(self).region
        account_id = cdk.Stack.of(self).account

        bucket_name = f"ont-basecalling-{region}-{account_id}"

        # Separate access log bucket with S3-managed encryption
        # (KMS-managed encryption is not supported for server access logging targets)
        self.access_log_bucket = s3.Bucket(
            self,
            "Access Log Bucket",
            encryption=s3.BucketEncryption.S3_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="ONT Basecalling S3 Intelligent Tiering - Access Logs Bucket",
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INTELLIGENT_TIERING,
                            transition_after=Duration.days(
                                1
                            ),  # Needs to be set to a value >0 for transition to occur
                        )
                    ],
                )
            ],
            removal_policy=cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        self.s3_bucket = s3.Bucket(
            self,
            "S3 Bucket",
            bucket_name=bucket_name,
            server_access_logs_bucket=self.access_log_bucket,
            server_access_logs_prefix="access_logs/",
            encryption=s3.BucketEncryption.KMS_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            lifecycle_rules=[
                s3.LifecycleRule(
                    id="ONT Basecalling S3 Intelligent Tiering - Data Bucket",
                    transitions=[
                        s3.Transition(
                            storage_class=s3.StorageClass.INTELLIGENT_TIERING,
                            transition_after=Duration.days(
                                1
                            ),  # Needs to be set to a value >0 for transition to occur
                        )
                    ],
                )
            ],
            removal_policy=cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        self.ssm_parameter_data_s3_bucket = ssm.StringParameter(
            self,
            "SSM parameter S3 bucket",
            parameter_name="/ont-basecalling/storage-s3-bucket",
            string_value=self.s3_bucket.bucket_name,
        )

        # Create IAM role for S3 Batch Operations
        self.batch_operations_role = iam.Role(
            self,
            "S3 Batch Operations Role",
            assumed_by=iam.ServicePrincipal("batchoperations.s3.amazonaws.com"),
            description="IAM role for S3 Batch Operations to copy files between buckets",
        )

        # Add permissions to read the manifest file
        self.batch_operations_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "s3:GetObject",
                    "s3:GetObjectVersion",
                ],
                resources=[
                    f"{self.s3_bucket.bucket_arn}/s3-batch-operations/manifests/*",  # Manifest files
                ],
            )
        )

        # Add permissions to write batch operation reports
        self.batch_operations_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=[
                    "s3:PutObject",
                ],
                resources=[
                    f"{self.s3_bucket.bucket_arn}/s3-batch-operations/reports/*",  # Report files
                ],
            )
        )

        self.batch_operations_role.apply_removal_policy(RemovalPolicy.DESTROY)

        # Store Batch Operation Role ARN in SSM for the data loading script
        self.ssm_parameter_lambda_arn = ssm.StringParameter(
            self,
            "SSM parameter S3 Batch Operations Role ARN",
            parameter_name="/ont-basecalling/s3-batch-operations-role-arn",
            string_value=self.batch_operations_role.role_arn,
        )

        # Create custom IAM role for Lambda
        lambda_role = iam.Role(
            self,
            "LambdaExecutionRole",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            inline_policies={
                "CloudWatchLogs": iam.PolicyDocument(
                    statements=[
                        iam.PolicyStatement(
                            effect=iam.Effect.ALLOW,
                            actions=[
                                "logs:CreateLogGroup",
                                "logs:CreateLogStream",
                                "logs:PutLogEvents"
                            ],
                            resources=[f"arn:aws:logs:{region}:{account_id}:log-group:/aws/lambda/s3-large-file-copy:*"]
                        ),
                        # Grant Lambda permissions to read from source and write to destination
                        iam.PolicyStatement(
                            effect=iam.Effect.ALLOW,
                            actions=[
                                "s3:GetObject",
                                "s3:GetObjectVersion"
                            ],
                            resources=[
                                "arn:aws:s3:::ont-open-data/cliveome_kit14_2022.05/gdna/flowcells/ONLA29134/20220510_1127_5H_PAM63974_a5e7a202/fast5_pass/*",
                                "arn:aws:s3:::ont-open-data/giab_2025.01/flowcells/HG001/PAW79146/pod5/*"
                            ]
                        ),
                        iam.PolicyStatement(
                            effect=iam.Effect.ALLOW,
                            actions=[
                                "s3:PutObject",
                                "s3:PutObjectAcl",
                                "s3:GetObject"
                            ],
                            resources=[
                                f"{self.s3_bucket.bucket_arn}/sample_data/cliveome/*",
                                f"{self.s3_bucket.bucket_arn}/sample_data/giab/*"
                            ]
                        )
                    ]
                )
            }
        )

        # Store lambda role for nag suppressions
        self.lambda_role = lambda_role

        # Create Lambda function for large file copy
        self.large_file_copy_function = _lambda.Function(
            self,
            "LargeFileCopyFunction",
            function_name="ONTBasecallingCopyLargeObjectsLambdaFunction",
            description="Lambda function to copy objets >5GB with S3 Batch Operations",
            runtime=_lambda.Runtime.PYTHON_3_14,
            handler="index.handler",
            code=_lambda.Code.from_asset(os.path.join(dirname, "..", "assets", "copy_large_objects_lambda")),
            timeout=Duration.minutes(15),
            memory_size=512,
            role=lambda_role,
        )

        # Grant S3 Batch Operations permission to invoke the Lambda function
        self.large_file_copy_function.add_permission(
            "S3BatchOperationsInvoke",
            principal=iam.ServicePrincipal("batchoperations.s3.amazonaws.com"),
            action="lambda:InvokeFunction"
        )

        # Add permission for batch operations role to invoke Lambda function
        self.batch_operations_role.add_to_policy(
            iam.PolicyStatement(
                effect=iam.Effect.ALLOW,
                actions=["lambda:InvokeFunction"],
                resources=[self.large_file_copy_function.function_arn],
            )
        )

        # Store Lambda function ARN in SSM for the data loading script
        self.ssm_parameter_lambda_arn = ssm.StringParameter(
            self,
            "SSM parameter Lambda ARN",
            parameter_name="/ont-basecalling/large-file-copy-lambda-arn",
            string_value=self.large_file_copy_function.function_arn,
        )
