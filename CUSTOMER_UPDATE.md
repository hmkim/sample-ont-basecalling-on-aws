# ONT Basecalling Pipeline — 업데이트 사항 공유

---

## 1. BAM Merge 방식 검토 (sambamba vs samtools)

### 테스트 환경
- Dorado 1.3.0 basecalling + alignment 출력물 (GIAB HG001, PAW79146)
- 2개 aligned BAM 파일 (각 ~142–148 MiB)
- ap-northeast-2 리전, S3 기반 데이터

### 결과 요약

| 방식 | 결과 | 비고 |
|------|------|------|
| sambamba merge + S3 process substitution | **실패** | sorted BAM 필요 |
| samtools merge + S3 process substitution | **성공** (5초, 291MB) | unsorted/sorted 모두 지원 |
| sambamba merge (로컬 sorted BAM) | **성공** | `-o` 옵션으로 sorted 출력 시 사용 가능 |

### 핵심 발견

1. **Dorado aligner 출력 모드에 따라 BAM sort 상태가 달라짐**
   - `dorado aligner ref input.bam > output.bam` → **unsorted** (SO:unknown)
   - `dorado aligner -o output.bam ref input.bam` → **sorted + indexed** (SO:coordinate, .bai 생성)

2. **sambamba merge는 sorted BAM만 지원**
   - 입력 BAM의 `@HD SO:coordinate` 헤더 필수
   - unsorted BAM 입력 시 즉시 에러: "file headers indicate that some files are not sorted"

3. **samtools merge는 제약 없이 동작**
   - unsorted/sorted BAM 모두 처리 가능
   - S3에서 process substitution(`<(aws s3 cp s3://... -)`)으로 직접 스트리밍 merge 가능
   - 로컬 디스크 staging 불필요

### 권장사항

| 시나리오 | 권장 도구 |
|----------|----------|
| 범용 (기본값) | **samtools merge** — 모든 BAM 타입 지원, S3 스트리밍 가능 |
| 대용량 sorted BAM 고속 merge | **sambamba merge** — 멀티스레드 성능 우수, sorted 필수 |

파이프라인 기본값은 `samtools`로 설정되어 있으며, `--merge_tool=sambamba` 옵션으로 전환 가능합니다.

---

## 2. g7e 인스턴스 벤치마크

### 인스턴스 사양 비교

| 항목 | g6e.xlarge | g7e.2xlarge |
|------|-----------|-------------|
| GPU | NVIDIA L40S | NVIDIA RTX PRO Server 6000 |
| VRAM | 45 GB | **96 GB** |
| vCPU | 4 | 8 |
| RAM | 32 GB | 64 GB |
| NVMe | 250 GB | **1,900 GB** |
| On-Demand (서울) | $2.288/hr | $4.135/hr |
| Spot (서울) | $0.666/hr | **$0.615/hr** |
| Spot 할인율 | 71% | **85%** |

### 벤치마크 결과 (HAC model, GIAB HG001)

| 항목 | g6e.xlarge | g7e.2xlarge |
|------|-----------|-------------|
| 테스트 입력 | 1 POD5 (1.5GB) / task | 2 POD5 (3.0GB) / task |
| GPU 연산 시간 (realtime) | 46–47초 / 1 POD5 | **44초 / 2 POD5** |
| **상대 처리량** | 1x | **~2x** |
| 인스턴스 시작~완료 (duration) | 5m 19s | 4m 59s |
| P5 동등 성능 필요 대수 | 11대 | **6대** |

**결론:** g7e.2xlarge는 g6e.xlarge 대비 약 **2배 처리량**을 보이면서 Spot 가격은 오히려 더 저렴합니다.

---

## 3. Spot vs On-Demand 운영 전략

### Spot 가용성 현황 (ap-northeast-2, 2026-05-23)

| 인스턴스 | Spot 가격 | Spot 가용성 |
|----------|-----------|------------|
| g6e.xlarge | $0.666/hr | **높음** (즉시 시작, 안정적) |
| g7e.2xlarge | $0.615/hr | **제한적** (10–20분 대기 발생, 용량 부족 가능) |

### 테스트 중 확인된 Spot 이슈

1. **g6e.xlarge Spot**: 11대 중 3대가 Spot 중단(termination) 발생 → Nextflow `-resume`으로 자동 복구 가능
2. **g7e.2xlarge Spot**: 20분 이상 `RUNNABLE` 상태 대기 → 인스턴스 할당 실패 → On-Demand 전환하여 성공

### 권장 운영 전략

```
우선순위 1: g7e.2xlarge Spot ($0.615/hr) — 최고 가성비
    ↓ Spot 용량 부족 시 (10분 이상 RUNNABLE)
우선순위 2: g6e.xlarge Spot ($0.666/hr) — 가용성 높음
    ↓ 긴급 작업 시
우선순위 3: g7e.2xlarge On-Demand ($4.135/hr) — 즉시 시작 보장
```

**Nextflow의 `-resume` 기능**으로 Spot 중단 시 자동 재시작됩니다. 완료된 task는 캐시되어 재실행하지 않습니다.

---

## 4. 비용 분석

### Flowcell 당 비용 (PAW79146 기준, ~99 Gbases, HAC model)

| 인스턴스 | 대수 | 소요시간 | On-Demand 비용 | Spot 비용 | $/Gbase (Spot) |
|----------|------|---------|---------------|-----------|----------------|
| g4dn.xlarge | 182 | ~23분 | $44.71 | $18.36 | $0.185 |
| g5.xlarge | 39 | ~22분 | $17.51 | $8.25 | $0.083 |
| g6e.xlarge | 11 | ~29분 | $12.07 | **$3.51** | $0.035 |
| **g7e.2xlarge** | **6** | **~25분** | $10.34 | **$1.54** | **$0.015** |

### 대규모 프로젝트 추정 (150 samples × 90 Gbases, SUP model)

SUP 모델은 HAC 대비 약 3배 느림. 아래는 HAC 비용 × 3으로 추정한 값입니다.

| 인스턴스 | On-Demand 총비용 | Spot 총비용 | g6e Spot 대비 절감 |
|----------|-----------------|------------|-------------------|
| g6e.xlarge | $4,921 | $1,432 | — |
| **g7e.2xlarge** | $4,214 | **$627** | **56% 절감** |

### 추가 비용 항목

| 항목 | 비용 |
|------|------|
| 테스트 데이터 cross-region 전송 (1TB, us-east-1 → ap-northeast-2) | ~$20 |
| S3 저장 비용 (1TB, Intelligent-Tiering) | ~$24/월 |
| NAT Gateway (데이터 전송) | 사용량에 따라 변동 |

---

## 5. 파이프라인 사용법

### 기본 Basecalling만 실행 (기존과 동일)

```bash
export AWS_ACCOUNT_ID=<your_account_id>
export AWS_REGION=ap-northeast-2

cd nextflow/ontbasecalling
nextflow run main.nf -profile awsbatch --use_spot=true --gpu_instance_type=g6
```

### Basecalling + Alignment + Merge (신규 기능)

```bash
nextflow run main.nf -profile awsbatch \
  --gpu_instance_type=g7 \
  --use_spot=true \
  --run_aligner=true \
  --reference=s3://your-bucket/reference/hg38.fa \
  --merge_tool=samtools
```

### 주요 파라미터

| 파라미터 | 설명 | 기본값 |
|----------|------|--------|
| `--run_aligner` | Alignment + Merge 활성화 | `false` |
| `--reference` | Reference 경로 (S3 URI 지원, 자동 staging) | — |
| `--merge_tool` | `samtools` 또는 `sambamba` | `samtools` |
| `--gpu_instance_type` | `g4`, `g5`, `g6`, `g7`, `p4`, `p5` | `g5` |
| `--use_spot` | Spot 인스턴스 사용 | `false` |

### 출력 구조

```
s3://ont-basecalling-<region>-<account>/nextflow/output/<timestamp>/
├── dorado_basecalling/     # 원본 basecalling BAM (per-batch)
├── dorado_aligner/         # Aligned sorted BAM + .bai index (per-batch)
└── merged/                 # 최종 merged BAM (단일 파일)
    └── merged.bam
```

---

## 6. 향후 작업 (선택)

| 항목 | 설명 | 우선순위 |
|------|------|---------|
| Full flowcell g7e 벤치마크 | 전체 735 POD5 파일로 정밀 throughput 측정 | 중 |
| Spot 자동 fallback | g7e Spot 실패 시 g6e Spot으로 자동 전환 | 중 |
| MMI 인덱스 사전 생성 | Reference .mmi 인덱스 미리 빌드하여 각 task에서 인덱싱 반복 방지 | 낮 |
| Sorted BAM E2E 검증 | `-o` 옵션으로 sorted+indexed 출력 end-to-end 확인 | 높 |
