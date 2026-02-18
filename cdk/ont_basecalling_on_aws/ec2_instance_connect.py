#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""
EC2 Instance Connect Endpoint construct for secure SSH access to EC2 instances.

This construct provides an optional EC2 Instance Connect Endpoint (EICE) that enables
secure SSH access to EC2 instances in private subnets without requiring a bastion host
or direct internet connectivity.

The EICE is particularly useful for troubleshooting scenarios where you need to login
directly into instances started by AWS Batch for problem investigations. It allows
developers and operators to:

1. Debug failed batch jobs by examining logs and system state
2. Investigate performance issues on compute instances  
3. Validate container configurations and runtime environments
4. Troubleshoot networking or storage connectivity issues

Security Benefits:
- No need to expose instances to the internet (0.0.0.0/0) on port 22
- All SSH traffic flows through AWS's managed infrastructure
- IAM-based access control with temporary SSH key injection
- Audit trail of all connection attempts through CloudTrail

Usage:
- AWS Management Console: EC2 > Instances > Connect > EC2 Instance Connect Endpoint
- AWS CLI: aws ec2-instance-connect ssh --instance-id <id> --connection-type eice

Note: EICE deployment is disabled by default to minimize infrastructure costs.
Enable only when troubleshooting capabilities are required.
"""

from aws_cdk import aws_ec2 as ec2, RemovalPolicy
from constructs import Construct
from typing import Optional


class Ec2InstanceConnect(Construct):
    """
    Construct for deploying EC2 Instance Connect Endpoint with associated security groups.
    
    This construct creates:
    1. Security group for the EICE (allows outbound SSH)
    2. EC2 Instance Connect Endpoint in a private subnet
    3. Security group for target instances (allows inbound SSH from EICE)
    
    The EICE enables secure SSH access to instances in private subnets without
    requiring bastion hosts or internet gateways.
    """

    def __init__(
        self, 
        scope: Construct, 
        construct_id: str, 
        vpc: ec2.Vpc,
        deploy_eice: bool = False,
        **kwargs
    ):
        """
        Initialize the EC2 Instance Connect Endpoint construct.
        
        Args:
            scope: The parent construct
            construct_id: Unique identifier for this construct
            vpc: The VPC where the EICE will be deployed
            deploy_eice: Whether to deploy the EICE (default: False)
            **kwargs: Additional keyword arguments
        """
        super().__init__(scope, construct_id, **kwargs)
        
        self.vpc = vpc
        self.deploy_eice = deploy_eice
        
        # Always create the security groups (needed for batch instances)
        self._create_security_groups()
        
        # Only create EICE if explicitly requested
        if self.deploy_eice:
            self._create_eice()
        else:
            self.ec2_instance_connect_endpoint = None

    def _create_security_groups(self) -> None:
        """Create security groups for EICE and target instances."""
        
        # Security group for EC2 Instance Connect Endpoint
        self.eice_security_group = ec2.SecurityGroup(
            self,
            "EC2InstanceConnectEndpointSecurityGroup",
            vpc=self.vpc,
            description="Security group for EC2 Instance Connect Endpoint",
            allow_all_outbound=False,  # We'll define specific outbound rules
        )

        # Add outbound rule to allow SSH traffic to any destination
        self.eice_security_group.add_egress_rule(
            ec2.Peer.any_ipv4(),
            ec2.Port.tcp(22),
            "Allow SSH traffic to any destination",
        )

        self.eice_security_group.apply_removal_policy(RemovalPolicy.DESTROY)

        # Security group for target instances (AWS Batch instances)
        self.batch_security_group = ec2.SecurityGroup(
            self,
            "BatchSecurityGroup",
            vpc=self.vpc,
            description="Security group for AWS Batch instances with EC2 Instance Connect access",
            allow_all_outbound=True,  # Allow all outbound traffic
        )

        # Add inbound rule to allow SSH traffic from the EC2 Instance Connect Endpoint
        # This rule is always added, even if EICE is not deployed, for consistency
        self.batch_security_group.add_ingress_rule(
            ec2.Peer.security_group_id(self.eice_security_group.security_group_id),
            ec2.Port.tcp(22),
            "Allow SSH traffic from EC2 Instance Connect Endpoint",
        )

        self.batch_security_group.apply_removal_policy(RemovalPolicy.DESTROY)

    def _create_eice(self) -> None:
        """Create the EC2 Instance Connect Endpoint."""
        
        # Create EC2 Instance Connect Endpoint in a private subnet
        self.ec2_instance_connect_endpoint = ec2.CfnInstanceConnectEndpoint(
            self,
            "EC2InstanceConnectEndpoint",
            subnet_id=self.vpc.select_subnets(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
            ).subnet_ids[0],
            security_group_ids=[self.eice_security_group.security_group_id],
            preserve_client_ip=False,  # Set to False for better security
            tags=[{"key": "Name", "value": "ONTBasecallingEC2InstanceConnectEndpoint"}],
        )

    @property
    def eice_deployed(self) -> bool:
        """Return whether the EICE was deployed."""
        return self.deploy_eice and self.ec2_instance_connect_endpoint is not None
