#!/usr/bin/env python
# -*- coding: utf-8 -*-


from aws_cdk import (
    aws_iam as iam,
    aws_appconfig as appconfig,
    aws_ecr as ecr,
    aws_ecr_assets as ecr_assets,
    aws_lambda as lambda_,
    RemovalPolicy,
    Duration,
    CustomResource,
    custom_resources,
    Size,
    Stack,
)
from constructs import Construct


class Docker(Construct):

    def __init__(self, scope: Construct, construct_id: str, params=None):
        super().__init__(scope, construct_id)

        # Get Dorado versions to build from params
        dorado_versions_to_build = params.dorado_versions if params and hasattr(params, 'dorado_versions') else ["1.3.0"]

        # Available Dorado versions
        available_dorado_versions = {
            "0.9.6": "dorado_0-9-6",
            "1.0.2": "dorado_1-0-2",
            "1.1.1": "dorado_1-1-1",
            "1.2.0": "dorado_1-2-0",
            "1.3.0": "dorado_1-3-0",
        }

        # Build sw_versions dict based on requested Dorado versions
        sw_versions = {}
        for version in dorado_versions_to_build:
            if version in available_dorado_versions:
                key = available_dorado_versions[version]
                sw_versions[key] = {
                    "name": "dorado",
                    "version": version,
                }
        
        # Always include pod5
        sw_versions["pod5"] = {
            "name": "pod5",
            "version": "0.3.35",
        }
        # Get unique software names
        sw_names = set(sw["name"] for sw in sw_versions.values())

        ecr_repositories = {}

        for repo_name in sw_names:
            ecr_repositories[repo_name] = ecr.Repository(
                self,
                f"ECR Repository {repo_name.capitalize()}",
                repository_name=f"ont-basecalling/{repo_name}",
                image_scan_on_push=True,
                empty_on_delete=True,
                removal_policy=RemovalPolicy.DESTROY,
            )

        # Docker image assets
        docker_images = {}

        for sw_version_key in sw_versions.keys():
            # Build image
            name = sw_versions[sw_version_key]["name"]
            version = sw_versions[sw_version_key]["version"]
            docker_images[sw_version_key] = ecr_assets.DockerImageAsset(
                self,
                f"Docker image {name} {version}",
                directory=f"../docker/{name}/{version}",
                file="Dockerfile",
                platform=ecr_assets.Platform.LINUX_AMD64,
            )

        # Create a custom role for the Lambda function with specific permissions
        lambda_role = iam.Role(
            self,
            "Copy Docker Image Lambda Role",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Role for Lambda function that copies Docker images between ECR repositories",
        )

        # Add ECR permissions
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "ecr:GetDownloadUrlForLayer",
                    "ecr:BatchCheckLayerAvailability",
                    "ecr:BatchGetImage",
                    "ecr:PutImage",
                    "ecr:InitiateLayerUpload",
                    "ecr:UploadLayerPart",
                    "ecr:CompleteLayerUpload",
                ],
                resources=[
                    image.repository.repository_arn for image in docker_images.values()
                ]
                + [repo.repository_arn for repo in ecr_repositories.values()],
            )
        )

        # Add CloudWatch Logs permissions using CDK naming pattern
        # CDK generates function names like: {StackName}-{ConstructId}-{Hash}
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                resources=[
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/lambda/{Stack.of(self).stack_name}-*CopyimageLambdafunction*",
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/lambda/{Stack.of(self).stack_name}-*CopyimageLambdafunction*:log-stream:*",
                ],
            )
        )

        # Create the Lambda function
        copy_docker_image_lambda = lambda_.Function(
            self,
            "Copy image Lambda function",
            function_name="ONTBasecallingCopyImageLambdaFunction",
            description="Lambda function to copy docker images from CDK repository to custom repositories",
            runtime=lambda_.Runtime.PYTHON_3_14,
            handler="index.handler",
            role=lambda_role,  # Use our custom role with specific permissions
            code=lambda_.Code.from_asset(
                path="assets/copy_docker_image_lambda",
                bundling={
                    "image": lambda_.Runtime.PYTHON_3_14.bundling_image,
                    "command": [
                        "bash",
                        "-c",
                        "pip install -r requirements.txt -t /asset-output && cp -au . /asset-output",
                    ],
                },
            ),
            ephemeral_storage_size=Size.gibibytes(10),
            memory_size=10240,
            timeout=Duration.minutes(15),
        )

        # Create a custom resource provider with specific permissions
        copy_docker_image_lambda_provider = custom_resources.Provider(
            self,
            "ONT Basecalling Copy Image Lambda Function Provider",
            on_event_handler=copy_docker_image_lambda,
            provider_function_name="ONTBasecallingCopyImageLambdaFunctionProvider",
        )

        # Grant ECR permissions
        for sw_version_key in sw_versions.keys():
            name = sw_versions[sw_version_key]["name"]
            docker_images[sw_version_key].repository.grant_pull(
                copy_docker_image_lambda_provider.on_event_handler
            )
            ecr_repositories[name].grant_pull_push(
                copy_docker_image_lambda_provider.on_event_handler
            )

        # Create custom resources for docker images
        copy_docker_image_resources = {}
        for sw_version_key in sw_versions.keys():
            name = sw_versions[sw_version_key]["name"]
            version = sw_versions[sw_version_key]["version"]
            copy_docker_image_resources[sw_version_key] = CustomResource(
                self,
                f"ONT Basecalling Copy Image Resource {sw_version_key}",
                service_token=copy_docker_image_lambda_provider.service_token,
                properties={
                    "sourceRepository": docker_images[sw_version_key].repository.repository_name,
                    "sourceTag": docker_images[sw_version_key].image_tag,
                    "destinationRepository": ecr_repositories[name].repository_name,
                    "destinationTag": version,
                    "forceUpdate": "2025-07-31-v4",  # Force update to re-run custom resource
                },
            )
            copy_docker_image_resources[sw_version_key].node.add_dependency(docker_images[sw_version_key])
