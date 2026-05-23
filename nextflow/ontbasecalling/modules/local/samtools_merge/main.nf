process SAMTOOLS_MERGE {

    input:
    path input_bams

    output:
    path 'merged.bam',   emit: merged_bam
    path 'versions.yml', emit: versions

    script:
    def args = task.ext.args ?: ''
    """
    samtools merge ${args} -@ ${task.cpus} merged.bam ${input_bams.join(' ')}

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        samtools: \$(samtools --version | head -1 | sed 's/samtools //')
    END_VERSIONS
    """
}
