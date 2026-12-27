/* SPDX-License-Identifier: GPL-2.0-only */
/* A region of kept memory as virtax's module gives it to a machine: made before the crash, looked for after it. */
int region_make(void);
/* before: no region was made since the last start, so the one that is there is of a start before that. */
void region_look(int before);
