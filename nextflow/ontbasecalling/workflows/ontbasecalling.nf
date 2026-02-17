/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    FUNCTIONS
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/

def countInputFiles(input_dir) {
    def extension = params.input_is_fast5 ? "fast5" : "pod5"
    def files = file("${input_dir}/*.${extension}")
    def count = files instanceof List ? files.size() : (files.exists() ? 1 : 0)
    log.info "Found ${count} ${extension} files in ${input_dir}"
    return count
}

def getInstanceCount() {
    if (params.gpu_instance_count != -1) {
        log.info "Setting GPU instance count based on gpu_instance_count parameter: ${params.gpu_instance_count}"
        return params.gpu_instance_count
    }
    def count = params.gpu_instance_type == 'p5' ? 1 :
                params.gpu_instance_type == 'p4' ? 2 :
                params.gpu_instance_type == 'g4' ? 184 :
                params.gpu_instance_type == 'g5' ? 39 :
                params.gpu_instance_type == 'g6' ? 11 : 1
    log.info "Setting GPU instance count based on gpu_instance_type parameter '${params.gpu_instance_type}': ${count}"
    return count
}

def calculateBatchSize(file_count) {
    def instance_count = getInstanceCount()
    def batch_size = Math.ceil(file_count as Double / instance_count as Double) as Integer
    log.info "Using ${instance_count} ${params.gpu_instance_type} instances for basecalling"
    log.info "Batch size: ${batch_size} input file(s) per instance"
    return batch_size
}

/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    IMPORT LOCAL MODULES/SUBWORKFLOWS
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/

//
// MODULE: Loaded from modules/local/
//
include { DORADO_BASECALLING } from '../modules/local/dorado_basecalling/main'
include { FAST5_TO_POD5      } from '../modules/local/fast5_to_pod5/main'

/*
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    RUN MAIN WORKFLOW
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
*/

workflow ONTBASECALLING {

    // Count input files
    def file_count = countInputFiles(params.input_dir)
    if (file_count == 0) {
        error "No input files found in ${params.input_dir}"
    }

    // Calculate batch size
    def batch_size = calculateBatchSize(file_count)

    ch_input_pod5 = Channel.empty()
    
    if (params.input_is_fast5) {
        ch_input_fast5 = Channel.fromPath( "$params.input_dir/*.fast5" )
        FAST5_TO_POD5(ch_input_fast5)
        ch_input_pod5 = FAST5_TO_POD5.out.pod5_files
    } else {
        ch_input_pod5 = Channel.fromPath( "$params.input_dir/*.pod5" )
    }

    DORADO_BASECALLING(
        ch_input_pod5.buffer(size: batch_size, remainder: true),
        params.model,
        params.merge_output
    )

}
