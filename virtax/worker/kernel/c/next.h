#ifndef VIRTAX_NEXT_H
#define VIRTAX_NEXT_H

#include <linux/ioctl.h>
#include <linux/sizes.h>
#include <linux/types.h>

/*
 * For a Linux that woke after a crash: it takes the dead one's memory for
 * itself, and a piece of it as the place where the next second Linux waits.
 * Which memory may be taken is decided by a program (raise/first, grow.rs);
 * here is looked again at what the kernel itself can see.
 *
 * On /dev/virtax-next, which is there only in such a Linux.
 */

/* Pages in the piece that nobody gets. */
struct virtax_next_hole {
	u64 at;
	u64 size;
};

/* What the piece is for. */
#define VIRTAX_NEXT_MEMORY 0	/* this Linux' own memory */
#define VIRTAX_NEXT_PLACE 1	/* the next second Linux */
#define VIRTAX_NEXT_LOW 2	/* its part below 4 GiB, when its place is above */

/*
 * Where a low part begins and what its size is a multiple of: as the kernel
 * takes them itself (CRASH_ALIGN in arch/x86/include/asm/crash_reserve.h).
 */
#define VIRTAX_NEXT_LOW_ALIGN SZ_16M

struct virtax_next_give {
	/* Whole blocks of memory, as /sys/devices/system/memory/block_size_bytes has them, but for a low part. */
	u64 at;
	u64 size;
	/* The struct virtax_next_hole, in order and apart from each other. A place has none. */
	u64 holes;
	u32 holes_count;
	u32 use;
	/* For a place: the address of the kernel's crashk_res or crashk_low_res, from /proc/kallsyms. */
	u64 resource;
	/* Out: the bytes that came to where they belong. */
	u64 given;
	/* Out: why nothing or not all of it was taken, in words. */
	char refused[128];
};

#define VIRTAX_NEXT_GIVE _IOWR('x', 96, struct virtax_next_give)

#if IS_ENABLED(CONFIG_MEMORY_HOTPLUG) && IS_ENABLED(CONFIG_CRASH_DUMP)
void virtax_next_start(void);
void virtax_next_end(void);
#else
static inline void virtax_next_start(void)
{
}
static inline void virtax_next_end(void)
{
}
#endif

#endif
