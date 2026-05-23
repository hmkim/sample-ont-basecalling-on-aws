#!/usr/bin/env bash
# Test sambamba merge reading BAM files directly from S3
#
# Usage:
#   ./test_sambamba_s3_streaming.sh s3://bucket/sample1_sorted.bam s3://bucket/sample2_sorted.bam [s3://bucket/sample3_sorted.bam ...]
#
# Prerequisites:
#   - aws CLI configured with appropriate permissions
#   - sambamba installed (apt-get install sambamba OR static binary)
#   - samtools installed (for validation)
#   - (Optional) mount-s3 for mountpoint test: https://github.com/awslabs/mountpoint-s3
#
# This script tests two S3 access patterns for BAM merging:
#   1. Process substitution: stream BAMs from S3 via aws s3 cp
#   2. S3 Mountpoint: mount bucket and access BAMs as local files

set -euo pipefail

if [ $# -lt 2 ]; then
    echo "Usage: $0 <s3://bucket/a.bam> <s3://bucket/b.bam> [s3://bucket/c.bam ...]"
    echo "  Provide at least 2 S3 BAM file paths to merge"
    exit 1
fi

S3_BAMS=("$@")
OUTPUT_DIR="/tmp/sambamba_s3_test_$$"
THREADS=8

mkdir -p "${OUTPUT_DIR}"

echo "=============================================="
echo " sambamba S3 Streaming Merge Test"
echo "=============================================="
echo ""
echo "Input BAMs: ${#S3_BAMS[@]} files"
for bam in "${S3_BAMS[@]}"; do
    echo "  - ${bam}"
done
echo "Output dir: ${OUTPUT_DIR}"
echo "Threads: ${THREADS}"
echo ""

# Prerequisites check
echo "--- Prerequisites Check ---"
for cmd in aws sambamba samtools; do
    if command -v ${cmd} &>/dev/null; then
        echo "  [OK] ${cmd}: $(${cmd} --version 2>&1 | head -1)"
    else
        echo "  [MISSING] ${cmd}"
        if [ "${cmd}" != "samtools" ]; then
            echo "ERROR: ${cmd} is required. Exiting."
            exit 1
        fi
    fi
done
echo ""

# --- Test 1: Process substitution streaming ---
echo "=============================================="
echo " Test 1: Process Substitution (aws s3 cp ... -)"
echo "=============================================="
echo ""

MERGE_CMD="sambamba merge -t ${THREADS} ${OUTPUT_DIR}/merged_streaming.bam"
for bam in "${S3_BAMS[@]}"; do
    MERGE_CMD="${MERGE_CMD} <(aws s3 cp ${bam} -)"
done

echo "Command:"
echo "  ${MERGE_CMD}"
echo ""

echo "Running..."
START_TIME=$(date +%s)
eval "${MERGE_CMD}" && STREAM_STATUS="SUCCESS" || STREAM_STATUS="FAILED"
END_TIME=$(date +%s)
STREAM_ELAPSED=$((END_TIME - START_TIME))

echo "Status: ${STREAM_STATUS}"
echo "Elapsed: ${STREAM_ELAPSED}s"

if [ "${STREAM_STATUS}" == "SUCCESS" ] && [ -f "${OUTPUT_DIR}/merged_streaming.bam" ]; then
    ls -lh "${OUTPUT_DIR}/merged_streaming.bam"
    if command -v samtools &>/dev/null; then
        echo "Validation (samtools quickcheck):"
        samtools quickcheck "${OUTPUT_DIR}/merged_streaming.bam" && echo "  [PASS] BAM is valid" || echo "  [FAIL] BAM is invalid"
    fi
fi
echo ""

# --- Test 2: S3 Mountpoint ---
echo "=============================================="
echo " Test 2: S3 Mountpoint (mount-s3)"
echo "=============================================="
echo ""

if command -v mount-s3 &>/dev/null; then
    BUCKET=$(echo "${S3_BAMS[0]}" | sed 's|s3://\([^/]*\)/.*|\1|')
    MOUNT_POINT="/tmp/s3_mount_$$"
    mkdir -p "${MOUNT_POINT}"

    echo "Bucket: ${BUCKET}"
    echo "Mount point: ${MOUNT_POINT}"
    echo ""

    echo "Mounting..."
    mount-s3 "${BUCKET}" "${MOUNT_POINT}" --read-only 2>/dev/null && MOUNT_OK=true || MOUNT_OK=false

    if [ "${MOUNT_OK}" == "true" ]; then
        MOUNT_MERGE_CMD="sambamba merge -t ${THREADS} ${OUTPUT_DIR}/merged_mountpoint.bam"
        for bam in "${S3_BAMS[@]}"; do
            KEY=$(echo "${bam}" | sed "s|s3://${BUCKET}/||")
            LOCAL_PATH="${MOUNT_POINT}/${KEY}"
            if [ -f "${LOCAL_PATH}" ]; then
                MOUNT_MERGE_CMD="${MOUNT_MERGE_CMD} ${LOCAL_PATH}"
            else
                echo "  WARNING: File not found at ${LOCAL_PATH}"
            fi
        done

        echo "Running..."
        START_TIME=$(date +%s)
        eval "${MOUNT_MERGE_CMD}" && MOUNT_STATUS="SUCCESS" || MOUNT_STATUS="FAILED"
        END_TIME=$(date +%s)
        MOUNT_ELAPSED=$((END_TIME - START_TIME))

        echo "Status: ${MOUNT_STATUS}"
        echo "Elapsed: ${MOUNT_ELAPSED}s"

        if [ "${MOUNT_STATUS}" == "SUCCESS" ] && [ -f "${OUTPUT_DIR}/merged_mountpoint.bam" ]; then
            ls -lh "${OUTPUT_DIR}/merged_mountpoint.bam"
            if command -v samtools &>/dev/null; then
                echo "Validation (samtools quickcheck):"
                samtools quickcheck "${OUTPUT_DIR}/merged_mountpoint.bam" && echo "  [PASS] BAM is valid" || echo "  [FAIL] BAM is invalid"
            fi
        fi

        echo ""
        echo "Unmounting..."
        umount "${MOUNT_POINT}" 2>/dev/null || fusermount -u "${MOUNT_POINT}" 2>/dev/null || true
    else
        echo "  [FAILED] Could not mount S3 bucket"
    fi

    rmdir "${MOUNT_POINT}" 2>/dev/null || true
else
    echo "  [SKIPPED] mount-s3 not installed"
    echo "  Install: https://github.com/awslabs/mountpoint-s3"
fi

# --- Test 3: samtools merge with process substitution ---
echo "=============================================="
echo " Test 3: samtools merge + Process Substitution"
echo "=============================================="
echo ""
echo "Note: sambamba requires sorted BAMs. dorado aligner outputs unsorted BAMs (SO:unknown)."
echo "      samtools merge can handle unsorted BAMs, making it more suitable for this workflow."
echo ""

SAMTOOLS_MERGE_CMD="samtools merge -@ ${THREADS} ${OUTPUT_DIR}/merged_samtools_streaming.bam"
for bam in "${S3_BAMS[@]}"; do
    SAMTOOLS_MERGE_CMD="${SAMTOOLS_MERGE_CMD} <(aws s3 cp ${bam} -)"
done

echo "Command:"
echo "  ${SAMTOOLS_MERGE_CMD}"
echo ""

echo "Running..."
START_TIME=$(date +%s)
eval "${SAMTOOLS_MERGE_CMD}" && SAMTOOLS_STREAM_STATUS="SUCCESS" || SAMTOOLS_STREAM_STATUS="FAILED"
END_TIME=$(date +%s)
SAMTOOLS_STREAM_ELAPSED=$((END_TIME - START_TIME))

echo "Status: ${SAMTOOLS_STREAM_STATUS}"
echo "Elapsed: ${SAMTOOLS_STREAM_ELAPSED}s"

if [ "${SAMTOOLS_STREAM_STATUS}" == "SUCCESS" ] && [ -f "${OUTPUT_DIR}/merged_samtools_streaming.bam" ]; then
    ls -lh "${OUTPUT_DIR}/merged_samtools_streaming.bam"
    if command -v samtools &>/dev/null; then
        echo "Validation (samtools quickcheck):"
        samtools quickcheck "${OUTPUT_DIR}/merged_samtools_streaming.bam" && echo "  [PASS] BAM is valid" || echo "  [FAIL] BAM is invalid"
        echo ""
        echo "Read count:"
        samtools view -c "${OUTPUT_DIR}/merged_samtools_streaming.bam"
    fi
fi
echo ""

echo ""
echo "=============================================="
echo " Summary"
echo "=============================================="
echo ""
echo "Test 1 (sambamba + Process Sub): ${STREAM_STATUS:-N/A} (${STREAM_ELAPSED:-0}s)"
echo "Test 2 (sambamba + S3 Mount):    ${MOUNT_STATUS:-SKIPPED} (${MOUNT_ELAPSED:-0}s)"
echo "Test 3 (samtools + Process Sub): ${SAMTOOLS_STREAM_STATUS:-N/A} (${SAMTOOLS_STREAM_ELAPSED:-0}s)"
echo ""
echo "Output files:"
ls -lh "${OUTPUT_DIR}"/*.bam 2>/dev/null || echo "  (none)"
echo ""
echo "Cleanup: rm -rf ${OUTPUT_DIR}"
