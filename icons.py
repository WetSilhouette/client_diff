"""Extract icons of vehicles that exist in the new client but not in the old one."""
import glob, os, re, shutil, sys, zipfile

VEHICLE = re.compile(r'^scripts/item_defs/vehicles/(\w+)/(\w+)\.xml$')
SKIP = {'list', 'customization'}
SIZES = ('180x135', '360x270', '600x450')

def packages(root, pattern):
    found = sorted(glob.glob(glob.escape(root) + '/res/packages/' + pattern))
    if not found:
        sys.exit('No %s in %s/res/packages - check the path' % (pattern, root))
    return found

def vehicles(root):
    with zipfile.ZipFile(packages(root, 'scripts.pkg')[0]) as z:
        matches = (VEHICLE.match(n) for n in z.namelist())
        return {m.groups() for m in matches if m and m[1] != 'common' and m[2] not in SKIP}

def main():
    if len(sys.argv) not in (3, 4):
        sys.exit('usage: icons.py <old_client> <new_client> [output_folder]')
    old, new = (os.path.expanduser(p) for p in sys.argv[1:3])
    out = os.path.expanduser(sys.argv[3]) if len(sys.argv) == 4 else \
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output', 'icons')
    added = sorted(vehicles(new) - vehicles(old))

    # path inside a package -> path inside the output folder
    wanted = {}
    for nation, tag in added:
        name = '%s-%s' % (nation, tag)
        folder = '%s/%s' % (nation, tag)
        for kind, sub in (('big', ''), ('small', 'small/'), ('contour', 'contour/')):
            wanted['gui/maps/icons/vehicle/%s%s.png' % (sub, name)] = '%s/%s.png' % (folder, kind)
        for size in SIZES:
            wanted['gui/maps/shop/vehicles/%s/%s.png' % (size, tag)] = '%s/shop_%s.png' % (folder, size)

    saved = set()
    for pkg in packages(new, 'gui-part*.pkg'):
        with zipfile.ZipFile(pkg) as z:
            for n in wanted.keys() & set(z.namelist()):
                target = os.path.join(out, wanted[n])
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, 'wb') as f:
                    f.write(z.read(n))
                saved.add(wanted[n])
                if '/600x450/' in n:  # extra copy: all large shop images in one folder
                    flat = os.path.join(out, '600x450', os.path.dirname(wanted[n]).replace('/', '-') + '.png')
                    os.makedirs(os.path.dirname(flat), exist_ok=True)
                    shutil.copyfile(target, flat)

    for nation, tag in added:
        name = '%s-%s' % (nation, tag)
        print('%-40s %d icons' % (name, sum(s.startswith('%s/%s/' % (nation, tag)) for s in saved)))
    print('%d new vehicles, %d icons saved to %s' % (len(added), len(saved), out))

if __name__ == '__main__':
    main()
