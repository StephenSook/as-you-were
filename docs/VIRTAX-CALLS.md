# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `virtax/worker/kernel/c/main.c`, start and end of the module: call `virtax_still_start` and `virtax_still_end`. Without them the crash path writes down nothing and the server counts as not protected.
