process DORADO_BASECALLING {

    input:
    path input_pod5
    val model
    val merge_output

    output:
    path '*.bam'       , emit: bam_files
    path 'versions.yml', emit: versions

    script:
    def args = task.ext.args ?: ''

    if ( merge_output )
        """
        dorado -vv
        POD5_FILE=${input_pod5[0]}
        BASE_NAME=\$(basename \${POD5_FILE} .pod5 | cut -d _ -f1,2,3)
        DIR_NAME=\$(dirname \${POD5_FILE})
        dorado basecaller $args ${model} \${DIR_NAME} > "\${BASE_NAME}-${task.index}.bam"

        cat <<-END_VERSIONS > versions.yml
        "${task.process}":
            dorado: \$(dorado --version 2>&1)
        END_VERSIONS
        """

    else
        """
        dorado -vv
        for POD5_FILE in ${input_pod5.join(' ')}; do
            BASE_NAME=\$(basename \${POD5_FILE} .pod5)
            dorado basecaller $args ${model} \${POD5_FILE} > \${BASE_NAME}.bam
        done

        cat <<-END_VERSIONS > versions.yml
        "${task.process}":
            dorado: \$(dorado --version 2>&1)
        END_VERSIONS
        """
}
