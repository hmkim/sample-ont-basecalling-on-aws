process FAST5_TO_POD5 {
    
    input:
    path input_fast5
    
    output:
    path '*.pod5'      , emit: pod5_files
    path 'versions.yml', emit: versions

    script:
    """
    for NAME in ${input_fast5.join(' ')}; do
        BASE_NAME=\$(basename \${NAME} .fast5)
        pod5 convert fast5 \${NAME} --output \${BASE_NAME}.pod5
    done

    cat <<-END_VERSIONS > versions.yml
    "${task.process}":
        pod5: \$(echo \$(pod5 --version 2>&1) | sed 's/^.*Pod5 version: //; s/ .*\$//')
    END_VERSIONS
    """
}
