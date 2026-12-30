/* SPDX-License-Identifier: Apache-2.0 */
/* virtax's monitor takes no kernel that begins below 1 MiB, and starts this one at its entry in 64-bit mode. */
ENTRY(odd_start)
PHDRS { all PT_LOAD FLAGS(7); }
SECTIONS {
  . = 0x100000;
  .text : { *(.start) *(.text*) } :all
  .rodata : { *(.rodata*) } :all
  .data : { *(.data*) } :all
  .bss : { odd_bss = .; *(.bss*) *(COMMON) odd_bss_end = .; } :all
  /DISCARD/ : { *(.note*) *(.comment*) *(.eh_frame*) }
}
