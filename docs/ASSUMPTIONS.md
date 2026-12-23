# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- A guest flush alone does not make a buffered log durable. Run `bash tests/rounds/disk.sh plain` on the revision with the control alone to count the missing blocks.

- Only the storage service may replace or truncate files under VIRTAX_KEEP_STORAGE. The monitor must keep their descriptors private and never resize them.
