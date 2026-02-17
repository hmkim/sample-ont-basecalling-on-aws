process SPLIT_POD5 {

    input:
    path(pod5_file)
    val(target_size)

    output:
    path("${file(pod5_file).getSimpleName()}_[0-9][0-9][0-9].pod5"), emit: split_pod5_files

    script:
    """
    #!/usr/bin/env python3

    import os
    from pathlib import Path
    import pod5

    input_file = "${pod5_file}"
    file_name_no_ext = Path(input_file).stem
    target_size_bytes = int(${target_size} * 1024 * 1024 * 1024)
    output_dir = os.getcwd()

    input_size = Path(input_file).stat().st_size

    # Calculate optimal split
    num_files = (input_size + target_size_bytes - 1) // target_size_bytes
    target_size_mb = target_size_bytes // 1024 // 1024

    print(f"Input file size: {input_size // 1024 // 1024}MB")
    print(f"Target size per file: {target_size_mb}MB")
    print(f"Creating {num_files} output files")

    with pod5.Reader(input_file) as reader:
        reads_iter = iter(reader.reads())

        for file_idx in range(num_files):
            output_file = Path(output_dir) / f"{file_name_no_ext}_{file_idx + 1:03d}.pod5"
            current_size = 0

            with pod5.Writer(output_file) as writer:
                while current_size < target_size_bytes:
                    try:
                        read_record = next(reads_iter)
                        writer.add_read(read_record.to_read())

                        # Estimate current file size (approximate)
                        current_size = Path(output_file).stat().st_size if output_file.exists() else 0

                        # For last file, continue until all reads are processed
                        if file_idx == num_files - 1:
                            continue

                    except StopIteration:
                        break

            actual_size = Path(output_file).stat().st_size // 1024 // 1024
            print(f"Created {output_file.name} ({actual_size}MB)")

    print(f"Split complete. {num_files} output files in {output_dir}")
    """
}
