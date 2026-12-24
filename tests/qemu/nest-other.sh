# nest-other.sh <no-notes|no-hooks>, in an installed server: the module is built once more with this part taken out, to see
# what that part costs. For looking only: a crash of this server keeps nothing.
set -e
src=$(echo /usr/src/virtax-host-*); version=${src#/usr/src/virtax-host-}
[ -e /root/crash.c ] || cp "$src/c/crash.c" /root/crash.c
cp /root/crash.c "$src/c/crash.c"
case $1 in
  no-notes) sed -i '/^static struct virtax_crash_kept \*virtax_crash_find(/,/^}/ s/^\tstruct virtax_crash_kept \*kept;$/&\n\n\tif (vcpu)\n\t\treturn NULL;/' "$src/c/crash.c" ;;
  no-hooks) sed -i '/^static const char \*virtax_crash_hook(void)/,/^}/ s/^\tunsigned int hooked, pointed;$/&\n\n\tif (head)\n\t\treturn NULL;/' "$src/c/crash.c" ;;
esac
diff /root/crash.c "$src/c/crash.c" || [ $? = 1 ]
dkms build --force -m virtax-host -v "$version" 2>&1 | tail -n 2
dkms install --force -m virtax-host -v "$version" 2>&1 | tail -n 2
