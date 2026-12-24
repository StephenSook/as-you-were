#include <linux/atomic.h>
#include <linux/module.h>
#include <linux/panic.h>
#include <linux/sprintf.h>
#include <linux/string.h>

#include "virtax.h"

#ifdef VIRTAX_TEST_HOOKS

/*
 * For the module's tests: the kernel panics at the so manieth step from now
 * on, of those that change what a second kernel finds in the kept region.
 * Reading it says how many were passed since it was written.
 */
static char step_named[32];
static unsigned long step_wanted;
static atomic_long_t steps_passed = ATOMIC_LONG_INIT(0);

void virtax_step(const char *name)
{
	if (step_named[0] && strcmp(name, step_named))
		return;
	if (atomic_long_inc_return(&steps_passed) == READ_ONCE(step_wanted))
		panic("virtax_host: a planted crash at step %lu, %s", step_wanted, name);
}

static int virtax_crash_at_set(const char *text, const struct kernel_param *parameter)
{
	const char *number = strchr(text, ':');
	unsigned long wanted;
	int error = kstrtoul(number ? number + 1 : text, 10, &wanted);

	if (error)
		return error;
	if (number && number - text >= sizeof(step_named))
		return -EINVAL;
	WRITE_ONCE(step_wanted, 0);
	strscpy(step_named, text, number ? number - text + 1 : 1);
	atomic_long_set(&steps_passed, 0);
	WRITE_ONCE(step_wanted, wanted);
	return 0;
}

static int virtax_crash_at_get(char *text, const struct kernel_param *parameter)
{
	return sysfs_emit(text, "%ld\n", atomic_long_read(&steps_passed));
}

static const struct kernel_param_ops virtax_crash_at_ops = {
	.set = virtax_crash_at_set,
	.get = virtax_crash_at_get,
};
module_param_cb(crash_at, &virtax_crash_at_ops, NULL, 0600);
MODULE_PARM_DESC(crash_at, "for tests: NUMBER or NAME:NUMBER panics the kernel at that step from now on, of those with the name when one is given, 0 at none; reads how many were passed since");

#else

/* Built without the tests' hooks (VIRTAX_MODULE_TEST_HOOKS): no step is counted and none crashes. */
void virtax_step(const char *name)
{
}

#endif
