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
