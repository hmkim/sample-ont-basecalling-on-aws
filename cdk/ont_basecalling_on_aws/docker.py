#!/usr/bin/env python
# -*- coding: utf-8 -*-

from aws_cdk import (
    aws_iam as iam,
    aws_ecr as ecr,
    aws_codebuild as codebuild,
    aws_s3_assets as s3_assets,
    aws_logs as logs,
    RemovalPolicy,
    Duration,
    CustomResource,
    custom_resources,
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

        # Always include samtools-sambamba for BAM merge operations
        sw_versions["samtools_sambamba"] = {
            "name": "samtools-sambamba",
            "version": "1.0.0",
        }

        # Get unique software names
        sw_names = set(sw["name"] for sw in sw_versions.values())

        # Create ECR repositories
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

        # Upload Docker contexts as S3 assets
        docker_context_assets = {}
        for sw_version_key, sw_info in sw_versions.items():
            name = sw_info["name"]
            version = sw_info["version"]
            docker_context_assets[sw_version_key] = s3_assets.Asset(
                self,
                f"Docker context {name} {version}",
                path=f"../docker/{name}/{version}",
            )

        # CodeBuild IAM role
        codebuild_role = iam.Role(
            self,
            "CodeBuild Docker Build Role",
            assumed_by=iam.ServicePrincipal("codebuild.amazonaws.com"),
            description="Role for CodeBuild to build and push Docker images to ECR",
        )

        # Grant ECR push permissions
        for repo in ecr_repositories.values():
            repo.grant_pull_push(codebuild_role)

        # Grant ECR auth token
        codebuild_role.add_to_policy(
            iam.PolicyStatement(
                actions=["ecr:GetAuthorizationToken"],
                resources=["*"],
            )
        )

        # Grant S3 read for Docker contexts
        for asset in docker_context_assets.values():
            asset.grant_read(codebuild_role)

        # CloudWatch Logs for CodeBuild
        log_group = logs.LogGroup(
            self,
            "CodeBuild Docker Build Logs",
            log_group_name=f"/aws/codebuild/{Stack.of(self).stack_name}-docker-build",
            retention=logs.RetentionDays.ONE_WEEK,
            removal_policy=RemovalPolicy.DESTROY,
        )

        # CodeBuild project for Docker builds
        build_project = codebuild.Project(
            self,
            "Docker Build Project",
            project_name=f"{Stack.of(self).stack_name}-docker-build",
            description="Builds Docker images for ONT Basecalling pipeline",
            environment=codebuild.BuildEnvironment(
                build_image=codebuild.LinuxBuildImage.STANDARD_7_0,
                compute_type=codebuild.ComputeType.LARGE,
                privileged=True,
            ),
            role=codebuild_role,
            timeout=Duration.minutes(60),
            logging=codebuild.LoggingOptions(
                cloud_watch=codebuild.CloudWatchLoggingOptions(
                    log_group=log_group,
                    enabled=True,
                ),
            ),
            build_spec=codebuild.BuildSpec.from_object({
                "version": "0.2",
                "phases": {
                    "pre_build": {
                        "commands": [
                            "echo Logging in to Amazon ECR...",
                            "aws ecr get-login-password --region $AWS_DEFAULT_REGION | docker login --username AWS --password-stdin $ECR_REGISTRY",
                            "echo Downloading Docker context from S3...",
                            "aws s3 cp $CONTEXT_S3_URI context.zip",
                            "mkdir -p docker_context && unzip -o context.zip -d docker_context",
                        ]
                    },
                    "build": {
                        "commands": [
                            "echo Building Docker image $IMAGE_NAME:$IMAGE_TAG...",
                            "docker build --platform linux/amd64 -t $IMAGE_NAME:$IMAGE_TAG -f docker_context/Dockerfile docker_context/",
                        ]
                    },
                    "post_build": {
                        "commands": [
                            "echo Tagging image...",
                            "docker tag $IMAGE_NAME:$IMAGE_TAG $ECR_REGISTRY/$IMAGE_NAME:$IMAGE_TAG",
                            "echo Pushing image to ECR...",
                            "docker push $ECR_REGISTRY/$IMAGE_NAME:$IMAGE_TAG",
                            "echo Build completed on $(date)",
                        ]
                    },
                },
            }),
        )

        # Lambda to trigger CodeBuild
        trigger_role = iam.Role(
            self,
            "CodeBuild Trigger Lambda Role",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            description="Role for Lambda that triggers CodeBuild Docker image builds",
        )

        trigger_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "codebuild:StartBuild",
                    "codebuild:BatchGetBuilds",
                ],
                resources=[build_project.project_arn],
            )
        )

        trigger_role.add_to_policy(
            iam.PolicyStatement(
                actions=[
                    "logs:CreateLogGroup",
                    "logs:CreateLogStream",
                    "logs:PutLogEvents",
                ],
                resources=[
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/lambda/{Stack.of(self).stack_name}-*DockerBuildTrigger*",
                    f"arn:aws:logs:{Stack.of(self).region}:{Stack.of(self).account}:log-group:/aws/lambda/{Stack.of(self).stack_name}-*DockerBuildTrigger*:log-stream:*",
                ],
            )
        )

        from aws_cdk import aws_lambda as lambda_

        trigger_lambda = lambda_.Function(
            self,
            "Docker Build Trigger Lambda",
            function_name="ONTBasecallingDockerBuildTrigger",
            description="Triggers CodeBuild to build and push Docker images",
            runtime=lambda_.Runtime.PYTHON_3_14,
            handler="index.handler",
            role=trigger_role,
            timeout=Duration.minutes(15),
            code=lambda_.Code.from_inline(TRIGGER_LAMBDA_CODE),
        )

        trigger_provider = custom_resources.Provider(
            self,
            "Docker Build Trigger Provider",
            on_event_handler=trigger_lambda,
            provider_function_name="ONTBasecallingDockerBuildTriggerProvider",
        )

        # Create Custom Resources for each Docker image build
        for sw_version_key, sw_info in sw_versions.items():
            name = sw_info["name"]
            version = sw_info["version"]
            asset = docker_context_assets[sw_version_key]

            CustomResource(
                self,
                f"Docker Build {sw_version_key}",
                service_token=trigger_provider.service_token,
                properties={
                    "projectName": build_project.project_name,
                    "imageName": f"ont-basecalling/{name}",
                    "imageTag": version,
                    "contextS3Uri": asset.s3_object_url,
                    "ecrRegistry": f"{Stack.of(self).account}.dkr.ecr.{Stack.of(self).region}.amazonaws.com",
                    "forceUpdate": "v1",
                },
            )


TRIGGER_LAMBDA_CODE = '''
import boto3
import time

codebuild = boto3.client("codebuild")


def handler(event, context):
    """
    CDK Provider on_event handler.
    Return a dict with PhysicalResourceId on success.
    Raise an exception on failure — Provider framework sends FAILED to CloudFormation.
    """
    request_type = event.get("RequestType")
    print(f"Processing {request_type} request")

    if request_type in ["Create", "Update"]:
        props = event["ResourceProperties"]
        project_name = props["projectName"]
        image_name = props["imageName"]
        image_tag = props["imageTag"]
        context_s3_uri = props["contextS3Uri"]
        ecr_registry = props["ecrRegistry"]

        print(f"Starting build: {image_name}:{image_tag}")

        response = codebuild.start_build(
            projectName=project_name,
            environmentVariablesOverride=[
                {"name": "IMAGE_NAME", "value": image_name, "type": "PLAINTEXT"},
                {"name": "IMAGE_TAG", "value": image_tag, "type": "PLAINTEXT"},
                {"name": "CONTEXT_S3_URI", "value": context_s3_uri, "type": "PLAINTEXT"},
                {"name": "ECR_REGISTRY", "value": ecr_registry, "type": "PLAINTEXT"},
            ],
        )

        build_id = response["build"]["id"]
        print(f"Build started: {build_id}")

        while True:
            time.sleep(15)
            builds = codebuild.batch_get_builds(ids=[build_id])
            build = builds["builds"][0]
            status = build["buildStatus"]
            phase = build.get("currentPhase", "UNKNOWN")
            print(f"Build {build_id}: status={status}, phase={phase}")

            if status == "SUCCEEDED":
                print(f"Build succeeded: {image_name}:{image_tag}")
                break
            elif status in ["FAILED", "FAULT", "STOPPED", "TIMED_OUT"]:
                logs_url = build.get("logs", {}).get("deepLink", "N/A")
                raise Exception(
                    f"Build {status} for {image_name}:{image_tag}. Logs: {logs_url}"
                )

    return {"PhysicalResourceId": f"{image_name}:{image_tag}" if request_type != "Delete" else event.get("PhysicalResourceId", "deleted")}
'''
