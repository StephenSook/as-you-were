# in the test server: puts a switch into the module's source, so that the hooks can go while a machine is kept. Never for a release.
import sys
p=sys.argv[1]; s=open(p).read()
def once(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
once("	if (hash_empty(virtax_crash_processors) && virtax_crash_hook()) {","	if (hash_empty(virtax_crash_processors) && !hooks_off && virtax_crash_hook()) {")
once("		if (hash_empty(virtax_crash_processors))\n			virtax_crash_unhook","		if (hash_empty(virtax_crash_processors) && !hooks_off)\n			virtax_crash_unhook")
once("static struct module *kvm;\n","static struct module *kvm;\nstatic bool hooks_off;\n")
once("static const struct kernel_param_ops kept_ops","""static int virtax_crash_switch(const char *text, const struct kernel_param *param)
{
	bool off;
	int error = kstrtobool(text, &off);

	if (error)
		return error;
	mutex_lock(&virtax_crash_lock);
	if (off != hooks_off && !hash_empty(virtax_crash_processors)) {
		if (off)
			virtax_crash_unhook(ARRAY_SIZE(hooks), ARRAY_SIZE(points));
		else if (virtax_crash_hook())
			error = -EIO;
	}
	if (!error)
		hooks_off = off;
	mutex_unlock(&virtax_crash_lock);
	return error;
}

static const struct kernel_param_ops switch_ops = { .set = virtax_crash_switch, .get = param_get_bool };
module_param_cb(hooks_off, &switch_ops, &hooks_off, 0600);

static const struct kernel_param_ops kept_ops""")
open(p,"w").write(s)
