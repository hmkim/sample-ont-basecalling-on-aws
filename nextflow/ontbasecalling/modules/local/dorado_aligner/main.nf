process DORADO_ALIGNER {

    input:
    path input_bam
    path reference

    output:
    path '*.aligned.bam',     emit: aligned_bam_files
    path '*.aligned.bam.bai', emit: aligned_bam_index, optional: true
    path 'versions.yml',      emit: versions

    script:
    def args = task.ext.args ?: ''
    def base_name = input_bam.baseName
    """
    dorado aligner ${args} -o ${base_name}.aligned.bam ${reference} ${input_bam}

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        dorado: \$(dorado --version 2>&1)
    END_VERSIONS
    """
}
