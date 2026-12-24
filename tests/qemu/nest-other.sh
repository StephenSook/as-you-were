# nest-other.sh <no-notes|no-hooks|other-memory|neither|as-it-is>, in an installed server: the module is built once more with this part
# taken out, to see what that part costs. For looking only: a crash of this server keeps nothing.
#   no-notes      the kernel's functions are followed, but no processor is found, so nothing is noted
#   no-hooks      nothing is followed. The machine's memory lies in the kept region
#   other-memory  all is followed and noted, but the machine's pages come from where ordinary ones do
set -e
src=$(echo /usr/src/virtax-host-*); version=${src#/usr/src/virtax-host-}
for file in crash page keep; do
  [ -e "/root/$file.c" ] || cp "$src/c/$file.c" "/root/$file.c"
  cp "/root/$file.c" "$src/c/$file.c"
done
take() {
case $1 in
  no-notes) sed -i '/^static struct virtax_crash_kept \*virtax_crash_find(/,/^}/ s/^\tstruct virtax_crash_kept \*kept;$/&\n\n\tif (vcpu)\n\t\treturn NULL;/' "$src/c/crash.c" ;;
  no-hooks) sed -i '/^static const char \*virtax_crash_hook(void)/,/^}/ s/^\tunsigned int hooked, pointed;$/&\n\n\tif (head)\n\t\treturn NULL;/' "$src/c/crash.c" ;;
  other-memory)
    sed -i 's/^\treturn virtax_keeps() ? virtax_keep_new() : virtax_page_spare();$/\treturn virtax_page_spare();/' "$src/c/page.c"
    sed -i -e '/^void virtax_keep_note(/,/^}/ s/^\tu64 note = VIRTAX_KEEP_NOTE(layer, index);$/&\n\n\tif (!virtax_keep_has(page))\n\t\treturn;/' \
      -e '/^void virtax_keep_place(/,/^}/ s/WARN_ON_ONCE(!virtax_keep_has(page))/!virtax_keep_has(page)/' "$src/c/keep.c" ;;
  neither) take no-hooks; take other-memory ;;
esac
}
take "$1"
for file in crash page keep; do diff "/root/$file.c" "$src/c/$file.c" || [ $? = 1 ]; done
dkms build --force -m virtax-host -v "$version" 2>&1 | tail -n 2
dkms install --force -m virtax-host -v "$version" 2>&1 | tail -n 2
