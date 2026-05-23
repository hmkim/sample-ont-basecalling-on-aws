process SAMBAMBA_MERGE {

    input:
    path input_bams

    output:
    path 'merged.bam',   emit: merged_bam
    path 'versions.yml', emit: versions

    script:
    def args = task.ext.args ?: ''
    """
    sambamba merge ${args} -t ${task.cpus} merged.bam ${input_bams.join(' ')}

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        sambamba: \$(sambamba --version 2>&1 | head -1)
    END_VERSIONS
    """
}
