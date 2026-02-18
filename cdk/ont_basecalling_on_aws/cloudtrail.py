#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
CloudTrail audit construct for logging S3 data events.

Implements mitigation M3 from the threat model: Enable AWS CloudTrail for S3 data events
to log all object-level API calls (GetObject, PutObject, DeleteObject).
Addresses threat T7 (unauthorized data access without audit trail).
"""

import aws_cdk as cdk
from aws_cdk import aws_s3 as s3, aws_cloudtrail as cloudtrail
from constructs import Construct


class CloudTrailAudit(Construct):

    def __init__(self, scope: Construct, construct_id: str, data_bucket: s3.IBucket):
        super().__init__(scope, construct_id)

        # Dedicated S3 bucket for CloudTrail logs
        self.log_bucket = s3.Bucket(
            self,
            "CloudTrail Log Bucket",
            encryption=s3.BucketEncryption.KMS_MANAGED,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            enforce_ssl=True,
            removal_policy=cdk.RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        # CloudTrail trail with S3 data event logging
        self.trail = cloudtrail.Trail(
            self,
            "S3 Data Events Trail",
            bucket=self.log_bucket,
            enable_file_validation=True,
            is_multi_region_trail=False,
        )

        # Add S3 data event selectors for the genomics data bucket
        self.trail.add_s3_event_selector(
            s3_selector=[cloudtrail.S3EventSelector(bucket=data_bucket)],
            include_management_events=False,
            read_write_type=cloudtrail.ReadWriteType.ALL,
        )
