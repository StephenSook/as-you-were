// SPDX-License-Identifier: GPL-2.0-only
/*
 * A device for one test only: it takes what `virtax-vmm --processor-device` gives it, says so in the kernel's log, and
 * keeps each file until its own is closed. It does nothing with a processor. `refuse` is the number of one to turn away.
 * It takes no lock: the one monitor that has it open asks for one processor after the other.
 */
#define pr_fmt(text) "test-processors: " text

#include <linux/file.h>
#include <linux/fs.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <linux/uaccess.h>

struct virtax_processor {
	char machine[64];
	__u32 number;
	__s32 file;
	char why[128];
};
#define VIRTAX_PROCESSOR _IOWR('x', 5, struct virtax_processor)

static int refuse = -1;
module_param(refuse, int, 0644);

struct given {
	unsigned int count;
	struct file *files[256];
};

static int given_open(struct inode *inode, struct file *file)
{
	struct given *given = kzalloc(sizeof(*given), GFP_KERNEL);

	if (!given)
		return -ENOMEM;
	file->private_data = given;
	return 0;
}

static long given_ioctl(struct file *file, unsigned int command, unsigned long at)
{
	struct given *given = file->private_data;
	struct virtax_processor asked;
	struct file *processor;

	if (command != VIRTAX_PROCESSOR || given->count == ARRAY_SIZE(given->files))
		return -ENOTTY;
	if (copy_from_user(&asked, (void __user *)at, sizeof(asked)))
		return -EFAULT;
	asked.machine[sizeof(asked.machine) - 1] = 0;
	if (refuse >= 0 && asked.number == refuse) {
		pr_info("%s: processor %u is refused\n", asked.machine, asked.number);
		strscpy(asked.why, "this test refuses it", sizeof(asked.why));
		return copy_to_user((void __user *)at, &asked, sizeof(asked)) ? -EFAULT : 0;
	}
	processor = fget(asked.file);
	if (!processor)
		return -EBADF;
	given->files[given->count++] = processor;
	pr_info("%s: processor %u is %pD\n", asked.machine, asked.number, processor);
	return 0;
}

static int given_release(struct inode *inode, struct file *file)
{
	struct given *given = file->private_data;

	pr_info("closed, %u files let go\n", given->count);
	while (given->count)
		fput(given->files[--given->count]);
	kfree(given);
	return 0;
}

static const struct file_operations given_operations = {
	.owner = THIS_MODULE,
	.open = given_open,
	.unlocked_ioctl = given_ioctl,
	.release = given_release,
};

static struct miscdevice device = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "test-processors",
	.fops = &given_operations,
	.mode = 0600,
};
module_misc_device(device);
MODULE_DESCRIPTION("A device for one test only");
MODULE_LICENSE("GPL");
