import boto3
import cfnresponse
import json
import urllib3
import traceback
from typing import Dict, Any

ecr = boto3.client("ecr")
http = urllib3.PoolManager()


class DockerImageCopier:
    """Handles copying Docker images between ECR repositories."""

    def __init__(self):
        self.chunk_size = 5 * 1024 * 1024  # 5MB chunks
        self.progress_interval = 50  # Log progress every 10 chunks

    def get_source_image_manifest(
        self, source_repo: str, source_tag: str
    ) -> Dict[str, Any]:
        """Retrieve the manifest for the source image."""
        response = ecr.batch_get_image(
            repositoryName=source_repo, imageIds=[{"imageTag": source_tag}]
        )

        if not response["images"]:
            raise Exception(f"Source image not found: {source_repo}:{source_tag}")

        return json.loads(response["images"][0]["imageManifest"])

    def layer_exists_in_destination(self, dest_repo: str, layer_digest: str) -> bool:
        """Check if a layer already exists in the destination repository."""
        response = ecr.batch_check_layer_availability(
            repositoryName=dest_repo, layerDigests=[layer_digest]
        )
        # Check if the layer is available (not just present in the response)
        for layer in response.get("layers", []):
            if layer["layerDigest"] == layer_digest:
                return layer.get("layerAvailability") == "AVAILABLE"
        return False

    def get_layer_download_url(self, source_repo: str, layer_digest: str) -> str:
        """Get the download URL for a specific layer."""
        response = ecr.get_download_url_for_layer(
            repositoryName=source_repo, layerDigest=layer_digest
        )
        return response["downloadUrl"]

    def initiate_layer_upload(self, dest_repo: str) -> str:
        """Initialize a layer upload and return the upload ID."""
        response = ecr.initiate_layer_upload(repositoryName=dest_repo)
        return response["uploadId"]

    def stream_layer_data(
        self, layer_url: str, dest_repo: str, upload_id: str, layer_digest: str
    ) -> int:
        """Stream layer data from source to destination in chunks."""
        bytes_uploaded = 0
        part_number = 0

        response = http.request('GET', layer_url, preload_content=False, timeout=600)
        
        if response.status != 200:
            raise Exception(f"Failed to download layer: HTTP {response.status}")

        try:
            while True:
                chunk = response.read(self.chunk_size)
                if not chunk:
                    break

                ecr.upload_layer_part(
                    repositoryName=dest_repo,
                    uploadId=upload_id,
                    partFirstByte=bytes_uploaded,
                    partLastByte=bytes_uploaded + len(chunk) - 1,
                    layerPartBlob=chunk,
                )

                bytes_uploaded += len(chunk)
                part_number += 1

                # Log progress periodically
                if part_number % self.progress_interval == 0:
                    print(f"Uploaded {bytes_uploaded:,} bytes for layer {layer_digest}")
        finally:
            response.release_conn()

        return bytes_uploaded

    def complete_layer_upload(
        self, dest_repo: str, upload_id: str, layer_digest: str
    ) -> None:
        """Complete the layer upload process."""
        ecr.complete_layer_upload(
            repositoryName=dest_repo, uploadId=upload_id, layerDigests=[layer_digest]
        )

    def abort_layer_upload(self, dest_repo: str, upload_id: str) -> None:
        """Abort a layer upload in case of error."""
        try:
            ecr.abort_layer_upload(repositoryName=dest_repo, uploadId=upload_id)
        except Exception as e:
            print(f"Warning: Failed to abort upload {upload_id}: {e}")

    def copy_single_layer(
        self,
        source_repo: str,
        dest_repo: str,
        layer: Dict[str, Any],
        layer_index: int,
        total_layers: int,
    ) -> None:
        """Copy a single layer from source to destination repository."""
        layer_digest = layer["digest"]
        layer_size = layer.get("size", 0)

        print(
            f"Processing layer {layer_index + 1}/{total_layers}: {layer_digest} (size: {layer_size:,} bytes)"
        )

        # Skip if layer already exists
        if self.layer_exists_in_destination(dest_repo, layer_digest):
            print(f"Layer {layer_digest} already exists, skipping")
            return

        # Get download URL and initialize upload
        layer_url = self.get_layer_download_url(source_repo, layer_digest)
        upload_id = self.initiate_layer_upload(dest_repo)

        try:
            # Stream the layer data
            bytes_uploaded = self.stream_layer_data(
                layer_url, dest_repo, upload_id, layer_digest
            )

            # Complete the upload
            self.complete_layer_upload(dest_repo, upload_id, layer_digest)

            print(
                f"Successfully copied layer {layer_digest} ({bytes_uploaded:,} bytes)"
            )

        except Exception as e:
            self.abort_layer_upload(dest_repo, upload_id)
            raise Exception(f"Failed to copy layer {layer_digest}: {str(e)}")

    def copy_all_layers(
        self, source_repo: str, dest_repo: str, manifest: Dict[str, Any]
    ) -> None:
        """Copy all layers from the source image to the destination repository."""
        # Include both image layers and config
        layers = list(manifest["layers"])
        layers.append(manifest["config"])

        print(f"Image has {len(layers)} layers to copy")

        for i, layer in enumerate(layers):
            self.copy_single_layer(source_repo, dest_repo, layer, i, len(layers))

    def put_image_manifest(
        self, dest_repo: str, dest_tag: str, manifest_json: str
    ) -> None:
        """Put the final image manifest in the destination repository."""
        ecr.put_image(
            repositoryName=dest_repo, imageManifest=manifest_json, imageTag=dest_tag
        )

    def copy_image(
        self, source_repo: str, source_tag: str, dest_repo: str, dest_tag: str
    ) -> None:
        """Main method to copy an entire Docker image between repositories."""
        print(
            f"Starting image copy from {source_repo}:{source_tag} to {dest_repo}:{dest_tag}"
        )

        # Get source image manifest
        manifest = self.get_source_image_manifest(source_repo, source_tag)
        manifest_json = json.dumps(manifest)

        # Copy all layers
        self.copy_all_layers(source_repo, dest_repo, manifest)

        # Put the final manifest
        self.put_image_manifest(dest_repo, dest_tag, manifest_json)

        print(f"Successfully copied image to {dest_repo}:{dest_tag}")


def extract_resource_properties(event: Dict[str, Any]) -> tuple[str, str, str, str]:
    """Extract required properties from the CloudFormation event."""
    properties = event["ResourceProperties"]
    return (
        properties["sourceRepository"],
        properties["sourceTag"],
        properties["destinationRepository"],
        properties["destinationTag"],
    )


def handle_create_or_update(event: Dict[str, Any]) -> None:
    """Handle CREATE or UPDATE CloudFormation events."""
    source_repo, source_tag, dest_repo, dest_tag = extract_resource_properties(event)

    copier = DockerImageCopier()
    copier.copy_image(source_repo, source_tag, dest_repo, dest_tag)


def send_success_response(event: Dict[str, Any], context: Any) -> None:
    """Send a success response to CloudFormation."""
    cfnresponse.send(
        event,
        context,
        cfnresponse.SUCCESS,
        None,
        reason="Image copy completed successfully",
    )


def send_failure_response(
    event: Dict[str, Any], context: Any, error: Exception
) -> None:
    """Send a failure response to CloudFormation with error details."""
    error_message = f"Error: {str(error)}"
    print(error_message)
    traceback.print_exc()
    cfnresponse.send(event, context, cfnresponse.FAILED, None, reason=error_message)


def handler(event: Dict[str, Any], context: Any) -> None:
    """Main Lambda handler function."""
    try:
        request_type = event.get("RequestType")
        print(f"Processing {request_type} request")

        if request_type in ["Create", "Update"]:
            handle_create_or_update(event)

        send_success_response(event, context)

    except Exception as e:
        send_failure_response(event, context, e)
