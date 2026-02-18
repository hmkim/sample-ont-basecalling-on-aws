#!/usr/bin/env python
# -*- coding: utf-8 -*-

from aws_cdk import Stack
from constructs import Construct

from ont_basecalling_on_aws.network import Network
from ont_basecalling_on_aws.storage import Storage
from ont_basecalling_on_aws.batch import Batch
from ont_basecalling_on_aws.docker import Docker
from ont_basecalling_on_aws.ec2_instance_connect import Ec2InstanceConnect
from ont_basecalling_on_aws.cloudtrail import CloudTrailAudit
from ont_basecalling_on_aws.budget import Budget
from ont_basecalling_on_aws.cdk_nag_suppressions import apply_suppressions


class Params:
    """
    A class to hold all parameters exchanged across CDK constructs in one place.
    """


class OntBasecallingOnAwsStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, capacity_reservation_id=None, capacity_reservation_az=None, dorado_versions=None, budget_amount=None, budget_email=None, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        self.params = Params()
        self.params.capacity_reservation_id = capacity_reservation_id
        self.params.capacity_reservation_az = capacity_reservation_az
        self.params.dorado_versions = dorado_versions if dorado_versions else ["1.3.0"]

        self.params.network = Network(self, "Network", params=self.params)
        self.params.storage = Storage(self, "Storage", params=self.params)
        
        # Create EC2 Instance Connect Endpoint construct
        # Set deploy_eice=True to enable EICE for troubleshooting AWS Batch instances
        self.params.ec2_instance_connect = Ec2InstanceConnect(
            self,
            "Ec2InstanceConnect",
            vpc=self.params.network.vpc,
            deploy_eice=False,  # Default: False - enable only when troubleshooting is needed
        )
        
        self.params.batch = Batch(self, "Batch", params=self.params)
        self.params.docker = Docker(self, "Docker", params=self.params)

        # CloudTrail S3 data event logging for the genomics data bucket
        self.params.cloudtrail = CloudTrailAudit(
            self,
            "CloudTrailAudit",
            data_bucket=self.params.storage.s3_bucket,
        )

        # AWS Budget with cost threshold alerts
        budget_kwargs = {}
        if budget_amount is not None:
            budget_kwargs["budget_amount"] = float(budget_amount)
        if budget_email is not None:
            budget_kwargs["budget_email"] = budget_email
        self.params.budget = Budget(self, "Budget", **budget_kwargs)

        # Apply CDK-nag suppressions
        apply_suppressions(self)
