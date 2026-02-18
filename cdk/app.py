#!/usr/bin/env python3

import os
import aws_cdk as cdk
import boto3
from aws_cdk import Aspects
from cdk_nag import AwsSolutionsChecks

from ont_basecalling_on_aws.ont_basecalling_on_aws_stack import OntBasecallingOnAwsStack

# Get AWS account and region from environment variables or defaults
environment = cdk.Environment(
    account=os.environ.get('AWS_ACCOUNT_ID', boto3.client("sts").get_caller_identity().get("Account")),
    region=os.environ.get('AWS_REGION', 'us-east-1'),
)

app = cdk.App()

# Get capacity reservation parameters from context
capacity_reservation_id = app.node.try_get_context("capacity_reservation_id")
capacity_reservation_az = app.node.try_get_context("capacity_reservation_az")

# Get Dorado versions to build from context, default to ["1.3.0"]
dorado_versions = app.node.try_get_context("dorado_versions")
if dorado_versions is None:
    dorado_versions = ["1.3.0"]

# Get budget configuration from context
budget_amount = app.node.try_get_context("budget_amount")
budget_email = app.node.try_get_context("budget_email")

stack = OntBasecallingOnAwsStack(
    app,
    "ONTBasecallingOnAWS",
    env=environment,
    capacity_reservation_id=capacity_reservation_id,
    capacity_reservation_az=capacity_reservation_az,
    dorado_versions=dorado_versions,
    budget_amount=budget_amount,
    budget_email=budget_email,
)

# Add AWS Solutions and HIPAA Security CDK-nag rules
Aspects.of(app).add(AwsSolutionsChecks())

app.synth()
