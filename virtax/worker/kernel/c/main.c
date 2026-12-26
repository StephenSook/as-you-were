#include <linux/init.h>
#include <linux/module.h>

#include "abi.h"
#include "crash.h"
#include "keep.h"
#include "next.h"
#include "still.h"
#include "virtax.h"

/*
 * Read only: says to the worker that this module copies to and from its
 * callers only with none of its locks held, so that a caller may read a
 * region while its own threads fault on a mapping of it.
 */
static bool copies_outside_locks = true;
module_param(copies_outside_locks, bool, 0444);
MODULE_PARM_DESC(copies_outside_locks, "copies to and from callers only with no lock held (read only)");

/*
 * The ABI's number (abi.h), which programs read here before they use the
 * module and refuse one they do not know.
 */
static uint abi = VIRTAX_ABI;
module_param(abi, uint, 0444);
MODULE_PARM_DESC(abi, "the number of the ABI the module speaks (read only)");

extern const u32 virtax_abi_version;

#ifdef VIRTAX_TEST_HOOKS
static uint fail_start;
module_param(fail_start, uint, 0400);
MODULE_PARM_DESC(fail_start, "for tests: which step of the module's start fails that comes after the kept region is looked through, counted from 1; 0 none");
static uint start_steps;
module_param(start_steps, uint, 0400);
MODULE_PARM_DESC(start_steps, "for tests: how many of these steps there were (read only)");

static int __init virtax_start_fails(void)
{
	return ++start_steps == fail_start ? -ENOMEM : 0;
}
#else
#define virtax_start_fails() 0
#endif

static int __init virtax_host_init(void)
{
	int error;

	if (virtax_abi_version != VIRTAX_ABI) {
		pr_err("virtax_host: abi.zig says ABI %u and abi.h %u: the module is not built from one ABI\n",
		       virtax_abi_version, VIRTAX_ABI);
		return -EINVAL;
	}

	if (!VIRTAX_CAN_INSERT) {
		pr_err("virtax_host: this kernel cannot install a page in a fault with vmf_insert_page_mkwrite; it needs 6.17 or later\n");
		return -ENODEV;
	}
	if (!virtax_host_ready())
		return -ENODEV;
	error = virtax_pages_init();
	if (error)
		return error;
	error = virtax_inodes_init();
	if (error)
		goto pages;
	virtax_keep_init();
	/*
	 * What was found in the kept region counts once nothing can fail here any
	 * more. Whoever opens a device before that waits for the lock.
	 */
	virtax_lock();
	error = virtax_start_fails() ?: misc_register(&virtax_control_device);
	if (error)
		goto keep;
	error = virtax_start_fails() ?: misc_register(&virtax_memory_device);
	if (error)
		goto control;
	error = virtax_start_fails() ?: misc_register(&virtax_storage_device);
	if (error)
		goto memory;
	error = virtax_start_fails() ?: virtax_away_start();
	if (error)
		goto storage;
	virtax_keep_take_over();
	virtax_unlock();
	/* Neither can fail the start. Both write into the room, so not before what was found counts. */
	virtax_crash_start();
	virtax_still_start();
	virtax_next_start();
	return 0;
storage:
	misc_deregister(&virtax_storage_device);
memory:
	misc_deregister(&virtax_memory_device);
control:
	misc_deregister(&virtax_control_device);
keep:
	virtax_unlock();
	virtax_host_forget();
	virtax_keep_exit();
	virtax_inodes_exit();
pages:
	virtax_pages_exit();
	return error;
}

static void __exit virtax_host_exit(void)
{
	virtax_next_end();
	virtax_still_end();
	virtax_crash_end();
	virtax_away_stop();
	misc_deregister(&virtax_storage_device);
	misc_deregister(&virtax_memory_device);
	misc_deregister(&virtax_control_device);
	virtax_host_forget();
	virtax_keep_exit();
	virtax_inodes_exit();
	virtax_pages_exit();
}

module_init(virtax_host_init);
module_exit(virtax_host_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("virtax: the memory of the machines on a worker, in layers");
