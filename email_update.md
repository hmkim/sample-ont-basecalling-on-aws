**Subject:** ONT basecalling pipeline update — alignment/merge, g7e benchmark results

---

Hi team,

Quick update on the ONT basecalling pipeline. I've added a few capabilities and ran some benchmarks worth sharing.

**What's new:**

I extended the pipeline with an optional alignment + merge step. After basecalling, dorado aligner runs against a reference genome, and the per-batch BAMs are merged into a single output file. This is toggled with `--run_aligner=true` and defaults to off, so existing workflows are unaffected.

For merging, I tested both sambamba and samtools. sambamba requires sorted BAM input, while samtools handles both sorted and unsorted. Since dorado aligner only produces sorted output when using the `-o` flag (not stdout redirect), I've set `-o` as the default and made samtools the default merge tool for broader compatibility. Both options are available via `--merge_tool`.

I also confirmed that samtools merge works with S3 process substitution streaming — no local disk staging needed for the merge step.

**g7e benchmark:**

I tested g7e.2xlarge (RTX PRO Server 6000, 96GB VRAM) against g6e.xlarge (L40S, 45GB VRAM) in ap-northeast-2. The g7e processed 2 POD5 files in 44 seconds versus g6e doing 1 POD5 in 46 seconds — roughly 2x throughput. Spot pricing for g7e.2xlarge is actually lower than g6e.xlarge ($0.615/hr vs $0.666/hr, 85% discount from on-demand).

One caveat: g7e Spot availability was inconsistent during testing. Jobs sat in RUNNABLE for 20+ minutes before I switched to on-demand. For production, a fallback from g7e Spot to g6e Spot is advisable.

**Cost projection (ap-northeast-2, Spot):**

- g6e.xlarge: ~$3.51 per flowcell (11 instances, ~29 min)
- g7e.2xlarge: ~$1.54 per flowcell (6 instances, ~25 min)

For a 150-sample cohort at 90 Gbases each (SUP model), that's roughly $1,400 on g6e Spot vs $630 on g7e Spot.

**Infrastructure change:**

Docker image builds now run via CodeBuild instead of local DockerImageAsset. This removes the dependency on a local Docker daemon during `cdk deploy` and ensures consistent linux/amd64 builds regardless of the deployment machine.

Branch: https://github.com/hmkim/sample-ont-basecalling-on-aws/tree/feature/alignment-merge-pipeline

Best,
Brandon
