"""Compare vehicle stats of two clients and write report.html (Russian) and report.en.html (new and changed vehicles only)."""
import base64, gettext, glob, json, os, re, struct, sys, zipfile

VEHICLE = re.compile(r'^scripts/item_defs/vehicles/(\w+)/(\w+)\.xml$')
NATIONS = {'china': 'Китай', 'czech': 'Чехословакия', 'france': 'Франция', 'germany': 'Германия',
           'italy': 'Италия', 'japan': 'Япония', 'poland': 'Польша', 'sweden': 'Швеция',
           'uk': 'Великобритания', 'usa': 'США', 'ussr': 'СССР'}
# keys that only affect looks, sound or client-side geometry
COSMETIC = re.compile(
    r'models|hitTester|[Ee]ffect|^camouflage$|emblem|customiz|[Ss]ound|^ww|recoil|exhaust|swinging|'
    r'[Tt]races|^tracks$|[Ss]pline|physicsShape|Texture|groundNodes|[Ww]heels|[Ss]uspension|'
    r'[Pp]osition|userString|[Dd]escription|^icon|[Ii]con$|^xmlns|[Nn]odes|[Mm]aterial|'
    r'physicalTracks|^rpm_|^impulse$|edgeByVisualModel|^i18n|[Ll]odDist|[Hh]angar|[Pp]ixie|[Aa]nimat|[Cc]amera|^ids$')

def unpack(data):
    """Binary BigWorld XML -> (own value, [(name, child), ...]); leaf children are plain values."""
    if data[:4] != b'\x45\x4e\xa1\x62':
        raise ValueError('not a packed XML file')
    pos, names = 5, []
    while True:
        end = data.index(b'\0', pos)
        s, pos = data[pos:end], end + 1
        if not s:
            break
        names.append(s.decode())

    def value(kind, chunk):
        if kind == 0:
            return element(chunk)
        if kind == 1:
            return chunk.decode('utf-8', 'replace')
        if kind == 2:
            return int.from_bytes(chunk, 'little', signed=True)
        if kind == 3:
            f = [round(x, 4) for x in struct.unpack('<%df' % (len(chunk) // 4), chunk)]
            return f[0] if len(f) == 1 else f
        if kind == 4:
            return bool(chunk and chunk[0])
        return base64.b64encode(chunk).decode()

    def element(b):
        count, own = struct.unpack_from('<HI', b, 0)
        heads = [struct.unpack_from('<HI', b, 6 + 6 * i) for i in range(count)]
        base = 6 + 6 * count
        prev = own & 0xFFFFFFF
        result = value(own >> 28, b[base:base + prev]) if prev else ''
        children = []
        for name, d in heads:
            end = d & 0xFFFFFFF
            children.append((names[name], value(d >> 28, b[base + prev:base + end])))
            prev = end
        return result, children

    return element(data[pos:])

def tree(node):
    """Unpacked element -> nested dict; an element's own text is stored under ''."""
    if not isinstance(node, tuple):
        return node
    own, children = node
    if not children:
        return own
    result = {} if own == '' else {'': own}
    for name, child in children:
        key, i = name, 2
        while key in result:
            key, i = '%s#%d' % (name, i), i + 1
        result[key] = tree(child)
    return result

def as_dict(v):
    if isinstance(v, dict):
        return v
    return {} if v == '' else {'': v}

def merge(base, over):
    base, over = dict(as_dict(base)), as_dict(over)
    for k, v in over.items():
        if k == '' and v == 'shared':
            continue
        base[k] = merge(base[k], v) if k in base and isinstance(base[k], dict) else v
    return base

class Client:
    def __init__(self, root):
        self.root = root
        path = os.path.join(root, 'res', 'packages', 'scripts.pkg')
        if not os.path.isfile(path):
            sys.exit('No %s - check the client path' % path)
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())
        self.cache, self.texts = {}, {}

    def xml(self, path):
        if path not in self.cache:
            full = 'scripts/item_defs/vehicles/' + path
            self.cache[path] = as_dict(tree(unpack(self.zip.read(full)))) if full in self.names else {}
        return self.cache[path]

    def vehicles(self):
        found = (VEHICLE.match(n) for n in self.names)
        return {m.groups() for m in found
                if m and m[1] != 'common' and m[2] not in ('list', 'customization')}

    def text(self, key, fallback):
        m = re.match(r'#(\w+):(.+)', str(key))
        if not m:
            return fallback
        if m[1] not in self.texts:
            try:
                with open(os.path.join(self.root, 'res', 'text', 'lc_messages', m[1] + '.mo'), 'rb') as f:
                    self.texts[m[1]] = gettext.GNUTranslations(f)
            except OSError:
                self.texts[m[1]] = gettext.NullTranslations()
        found = self.texts[m[1]].gettext(m[2])
        return fallback if found == m[2] else found

    def module(self, nation, kind, name, data):
        """Shared component from components/<kind>.xml overridden by the vehicle's own values."""
        listed = as_dict(self.xml('%s/components/%s.xml' % (nation, kind)).get('shared', {}))
        shared = listed.get(name, {})
        return merge(shared, data)

    def vehicle(self, nation, tag):
        v = dict(self.xml('%s/%s.xml' % (nation, tag)))
        for kind in ('chassis', 'engines', 'radios', 'fuelTanks', 'turrets0'):
            v[kind] = {name: self.module(nation, 'turrets' if kind == 'turrets0' else kind, name, data)
                       for name, data in as_dict(v.get(kind, {})).items() if name}
        shells = self.xml(nation + '/components/shells.xml')
        for turret in v['turrets0'].values():
            guns = {}
            for name, data in as_dict(turret.get('guns', {})).items():
                gun = self.module(nation, 'guns', name, data)
                gun['shots'] = {s: merge(shells.get(s, {}), shot)
                                for s, shot in as_dict(gun.get('shots', {})).items() if s}
                guns[name] = gun
            turret['guns'] = guns
        return v

def flatten(node, path=(), out=None):
    out = {} if out is None else out
    if isinstance(node, dict):
        for k, v in node.items():
            if not COSMETIC.search(k):
                flatten(v, path + (k,) if k else path, out)
    elif node != '' and node != 'shared':
        out[path] = node
    return out

def modules(node, path=()):
    """Paths of all modules and shells, so a whole added or removed one is reported as one line."""
    for k, v in node.items():
        if k in ('chassis', 'engines', 'radios', 'fuelTanks', 'turrets0', 'guns', 'shots'):
            for name, data in as_dict(v).items():
                yield path + (k, name)
                if isinstance(data, dict):
                    yield from modules(data, path + (k, name))

LABELS = {
    'chassis': 'Ходовая', 'engines': 'Двигатель', 'radios': 'Радиостанция', 'fuelTanks': 'Топливный бак',
    'turrets0': 'Башня', 'guns': 'Орудие', 'shots': 'Снаряд', 'hull': 'Корпус', 'armor': 'Броня',
    'speedLimits': 'Макс. скорость', 'forward': 'вперёд', 'backward': 'назад', 'invisibility': 'Маскировка',
    'moving': 'в движении', 'still': 'на месте', 'firePenalty': 'при выстреле', 'maxHealth': 'прочность',
    'weight': 'масса', 'power': 'мощность', 'fireStartingChance': 'шанс пожара',
    'rotationSpeed': 'скорость поворота', 'circularVisionRadius': 'обзор', 'reloadTime': 'перезарядка',
    'aimingTime': 'сведение', 'shotDispersionRadius': 'разброс', 'shotDispersionFactors': 'Стабилизация',
    'maxAmmo': 'боекомплект', 'piercingPower': 'бронепробитие', 'damage': 'Урон', 'devices': 'по модулям',
    'speed': 'скорость', 'caliber': 'калибр', 'price': 'цена', 'level': 'уровень', 'crew': 'Экипаж',
    'clip': 'Барабан', 'count': 'количество', 'rate': 'темп', 'pitchLimits': 'Углы наклона',
    'minPitch': 'вверх', 'maxPitch': 'вниз', 'turretYawLimits': 'углы поворота',
    'terrainResistance': 'сопротивление грунта', 'maxLoad': 'грузоподъёмность', 'repairCost': 'стоимость ремонта',
    'maxRegenHealth': 'восстановление прочности', 'afterShot': 'после выстрела',
    'unlocks': 'открывает', 'vehicle': 'машину', 'cost': 'опыт за исследование',
    'vehicleMovement': 'при движении', 'vehicleRotation': 'при повороте', 'turretRotation': 'при повороте башни',
}

# For most numbers more is better; these are the exceptions.
LOWER_IS_BETTER = re.compile(
    r'[Rr]eload|[Aa]iming|[Dd]ispersion|[Tt]ime|[Dd]elay|[Cc]ooldown|[Ii]nterval|[Dd]uration|'
    r'^weight$|[Ff]ireStartingChance|[Rr]epairCost|^price$|^cost$|terrainResistance|^afterShot$')
# no obvious better or worse
NEUTRAL = re.compile(r'^(crew|level|id|gravity|defaultPortion|maxDistance|firePenalty|tags|name)$|^mechanics$')

def verdict(path, old, new):
    """'good', 'bad' or '' when the direction of a change has no clear meaning."""
    def numbers(v):
        try:
            return [float(x) for x in (v if isinstance(v, list) else str(v).split())]
        except ValueError:
            return []
    a, b = numbers(old), numbers(new)
    if not a or len(a) != len(b) or isinstance(old, bool) or any(NEUTRAL.search(k) for k in path):
        return ''
    if any(k in ('minPitch', 'maxPitch', 'turretYawLimits', 'yawLimits') for k in path):
        a, b = [abs(x) for x in a], [abs(x) for x in b]  # a wider angle is better
        if path[-1] in ('minPitch', 'maxPitch'):
            a, b = a[1::2], b[1::2]  # curves are (position, angle) pairs
    signs = {(y > x) - (y < x) for x, y in zip(a, b)} - {0}
    if len(signs) != 1:
        return ''
    better = signs.pop() > 0
    if any(LOWER_IS_BETTER.search(k) for k in path):
        better = not better
    return 'good' if better else 'bad'

LANG = 'ru'
EN = {
    'Китай': 'China', 'Чехословакия': 'Czechoslovakia', 'Франция': 'France', 'Германия': 'Germany',
    'Италия': 'Italy', 'Япония': 'Japan', 'Польша': 'Poland', 'Швеция': 'Sweden',
    'Великобритания': 'UK', 'США': 'USA', 'СССР': 'USSR',
    'открывает': 'unlocks', 'машину': 'vehicle', 'опыт за исследование': 'research XP',
    'Ходовая': 'Suspension', 'Двигатель': 'Engine', 'Радиостанция': 'Radio', 'Топливный бак': 'Fuel tank',
    'Башня': 'Turret', 'Орудие': 'Gun', 'Снаряд': 'Shell', 'Корпус': 'Hull', 'Броня': 'Armor',
    'Макс. скорость': 'Top speed', 'вперёд': 'forward', 'назад': 'reverse', 'Маскировка': 'Concealment',
    'в движении': 'moving', 'на месте': 'stationary', 'при выстреле': 'when firing', 'прочность': 'HP',
    'масса': 'weight', 'мощность': 'power', 'шанс пожара': 'fire chance',
    'скорость поворота': 'traverse speed', 'обзор': 'view range', 'перезарядка': 'reload time',
    'сведение': 'aiming time', 'разброс': 'dispersion', 'Стабилизация': 'Stabilization',
    'боекомплект': 'ammo capacity', 'бронепробитие': 'penetration', 'Урон': 'Damage',
    'по модулям': 'to modules', 'скорость': 'speed', 'калибр': 'caliber', 'цена': 'price', 'уровень': 'tier',
    'Экипаж': 'Crew', 'Барабан': 'Clip', 'количество': 'count', 'темп': 'rate', 'Углы наклона': 'Pitch limits',
    'вверх': 'elevation', 'вниз': 'depression', 'углы поворота': 'traverse limits',
    'сопротивление грунта': 'terrain resistance', 'грузоподъёмность': 'load limit',
    'стоимость ремонта': 'repair cost', 'восстановление прочности': 'repaired HP',
    'после выстрела': 'after firing', 'при движении': 'moving', 'при повороте': 'hull traverse',
    'при повороте башни': 'turret traverse',
    'добавлено': 'added', 'удалено': 'removed', 'было': 'present', ' (осадный режим)': ' (siege mode)',
    'Прочность': 'Hit points', 'Бронепробитие': 'Penetration', 'Перезарядка, с': 'Reload, s',
    'Снарядов в барабане': 'Shells per clip', 'Урон в минуту (без экипажа)': 'DPM (no crew)',
    'Сведение, с': 'Aiming time, s', 'Разброс на 100 м': 'Dispersion at 100 m',
    'Скорость вперёд, км/ч': 'Top speed, km/h', 'Скорость назад, км/ч': 'Reverse speed, km/h',
    'Мощность двигателя, л.с.': 'Engine power, hp', 'Поворот ходовой, °/с': 'Hull traverse, °/s',
    'Поворот башни, °/с': 'Turret traverse, °/s', 'Обзор, м': 'View range, m',
}

def tr(text):
    return EN.get(text, text) if LANG == 'en' else text

def label(path, names):
    parts = []
    for i, k in enumerate(path):
        if i and path[i - 1] in ('chassis', 'engines', 'radios', 'fuelTanks', 'turrets0', 'guns', 'shots'):
            parts[-1] += ' «%s»' % names.get(k, k)
        elif path[0] == 'turrets0' and k == 'guns':
            parts = [tr('Орудие')]  # the turret name adds nothing before a gun
        else:
            parts.append(tr(LABELS.get(k, k)))
    return ' → '.join(parts)

def show(v):
    if isinstance(v, list):
        return ' '.join(show(x) for x in v)
    if isinstance(v, float):
        return '%g' % v
    return {True: ('yes' if LANG == 'en' else 'да'), False: ('no' if LANG == 'en' else 'нет')}[v] if isinstance(v, bool) else str(v)

def module_names(client, vehicle):
    names = {}
    for path in modules(vehicle):
        node = vehicle
        for k in path:
            node = node[k]
        if isinstance(node, dict):
            names[path[-1]] = client.text(node.get('userString'), path[-1])
    return names

def num(v):
    if isinstance(v, list):
        v = v[0] if v else None
    if isinstance(v, str):
        try:
            v = float(v.split()[0])
        except (ValueError, IndexError):
            return None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

def summary(v):
    """Headline stats of the top configuration (highest level module of each kind)."""
    def top(group):
        items = [x for x in as_dict(group).values() if isinstance(x, dict)]
        return max(reversed(items), key=lambda x: num(x.get('level')) or 0) if items else {}
    def get(node, *path):
        for k in path:
            node = as_dict(node).get(k, '')
        return num(node)
    turret = top(v.get('turrets0', {}))
    gun, engine = top(turret.get('guns', {})), top(v.get('engines', {}))
    chassis = top(v.get('chassis', {}))
    shot = next(iter(as_dict(gun.get('shots', {})).values()), {})
    hull_hp, turret_hp = get(v, 'hull', 'maxHealth'), get(turret, 'maxHealth')
    damage, reload, clip = get(shot, 'damage', 'armor'), get(gun, 'reloadTime'), get(gun, 'clip', 'count')
    single = (clip or 1) == 1 and damage and reload
    rows = [
        ('Прочность', hull_hp + turret_hp if hull_hp and turret_hp else hull_hp),
        ('Урон', damage), ('Бронепробитие', get(shot, 'piercingPower')),
        ('Перезарядка, с', reload), ('Снарядов в барабане', clip),
        ('Урон в минуту (без экипажа)', round(damage * 60 / reload) if single else None),
        ('Сведение, с', get(gun, 'aimingTime')), ('Разброс на 100 м', get(gun, 'shotDispersionRadius')),
        ('Скорость вперёд, км/ч', get(v, 'speedLimits', 'forward')),
        ('Скорость назад, км/ч', get(v, 'speedLimits', 'backward')),
        ('Мощность двигателя, л.с.', get(engine, 'power')),
        ('Поворот ходовой, °/с', get(chassis, 'rotationSpeed')),
        ('Поворот башни, °/с', get(turret, 'rotationSpeed')),
        ('Обзор, м', get(turret, 'circularVisionRadius')),
    ]
    return {tr(k): round(x, 3) for k, x in rows if x is not None}

def compare(old, new):
    old_set, result = old.vehicles(), []
    for nation, tag in sorted(new.vehicles()):
        cur = new.vehicle(nation, tag)
        if 'hull' not in cur:
            continue
        item = {'nation': tr(NATIONS.get(nation, nation)), 'tag': tag, 'status': 'new', 'changes': []}
        if (nation, tag) in old_set:
            prev = old.vehicle(nation, tag)
            a, b = flatten(prev), flatten(cur)
            ma, mb = set(modules(prev)), set(modules(cur))
            names = {**module_names(old, prev), **module_names(new, cur)}
            whole = []
            for word, paths in (('добавлено', mb - ma), ('удалено', ma - mb)):
                for p in sorted(paths):
                    if not any(p[:len(w)] == w for w in whole):
                        whole.append(p)
                        item['changes'].append([label(p, names), '—' if word == 'добавлено' else tr('было'),
                                                tr(word), ''])
            for p in sorted(set(a) | set(b)):
                if a.get(p) != b.get(p) and not any(p[:len(w)] == w for w in whole):
                    item['changes'].append([label(p, names), show(a[p]) if p in a else '—',
                                            show(b[p]) if p in b else '—',
                                            verdict(p, a.get(p, ''), b.get(p, ''))])
            if not item['changes']:
                continue
            item.update(status='changed', before=summary(prev))
        item['after'] = summary(cur)

        base = tag.replace('_siege_mode', '')
        info = new.xml(nation + '/list.xml').get(base, {})
        item['name'] = new.text(info.get('userString'), base) + (tr(' (осадный режим)') if base != tag else '')
        item['level'] = num(info.get('level'))
        result.append(item)
    return result

CLASSES = {'lightTank': 'light_tank', 'mediumTank': 'medium_tank', 'heavyTank': 'heavy_tank',
           'AT-SPG': 'tank_destroyer', 'SPG': 'spg'}

def export_new(new, items, path):
    """One text file listing every new vehicle: nation, class, tier, tags and key stats."""
    codes = {EN.get(v, v): k for k, v in NATIONS.items()}
    added = [i for i in items if i['status'] == 'new' and not i['tag'].endswith('_siege_mode')]
    blocks, short = [], []
    for item in added:
        nation = codes.get(item['nation'], item['nation'])
        listed = as_dict(new.xml(nation + '/list.xml').get(item['tag'], {}))
        tags = str(listed.get('tags', '')).split()
        kind = next((CLASSES[t] for t in tags if t in CLASSES), 'unknown')
        lines = [item['name'], '  tag: %s:%s' % (nation, item['tag']), '  nation: %s' % item['nation'],
                 '  class: %s' % kind, '  tier: %s' % item['level'], '  game tags: %s' % ' '.join(tags)]
        lines += ['  %s: %s' % (k, show(v)) for k, v in item['after'].items()]
        blocks.append((item['nation'], kind, item['level'] or 0, '\n'.join(lines)))
        role = next((t.split('_', 2)[2] for t in tags if t.startswith('role_') and t.count('_') > 1), '')
        role = {'break': 'breakthrough'}.get(role, role)
        short.append((item['nation'], item['level'] or 0, item['name'],
                      ' | '.join([item['name'], 'tier %s' % item['level'], kind.replace('_', ' ')]
                                 + ([role] if role else []))))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('New vehicles: %d\nStats: top configuration, no crew.\n\n' % len(added))
        f.write('\n\n'.join(b[3] for b in sorted(blocks)) + '\n')
    # compact list grouped by nation, for pasting into Discord
    groups = {}
    for nation, _, _, line in sorted(short):
        groups.setdefault(nation, []).append('- ' + line)
    short_path = os.path.splitext(path)[0] + '_short.txt'
    with open(short_path, 'w', encoding='utf-8') as f:
        f.write('**New vehicles (%d)**\n\n' % len(added))
        f.write('\n\n'.join('**%s**\n%s' % (n, '\n'.join(v)) for n, v in groups.items()) + '\n')
    print('%d new vehicles -> %s, %s' % (len(added), path, short_path))

def add_icons(root, items, ids):
    packs = [zipfile.ZipFile(p) for p in sorted(glob.glob(glob.escape(root) + '/res/packages/gui-part*.pkg'))]
    index = {n: z for z in packs for n in z.namelist()}
    for item, (nation, tag) in zip(items, ids):
        n = 'gui/maps/icons/vehicle/%s-%s.png' % (nation, tag.replace('_siege_mode', ''))
        if n in index:
            item['icon'] = 'data:image/png;base64,' + base64.b64encode(index[n].read(n)).decode()

def main():
    if len(sys.argv) not in (3, 4):
        sys.exit('usage: compare.py <old_client> <new_client> [report.html]')
    old, new = (Client(os.path.expanduser(p)) for p in sys.argv[1:3])
    here = os.path.dirname(os.path.abspath(__file__))
    out = os.path.expanduser(sys.argv[3]) if len(sys.argv) == 4 else os.path.join(here, 'output', 'reports', 'report.html')
    lists = os.path.join(here, 'output', 'lists')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    os.makedirs(lists, exist_ok=True)
    versions = []
    for c in (old, new):
        try:
            with open(os.path.join(c.root, 'version.xml'), encoding='utf-8') as f:
                versions.append(re.search(r'<version>\s*(.*?)\s*</version>', f.read())[1])
        except (OSError, TypeError):
            versions.append(os.path.basename(c.root))
    with open(os.path.join(here, 'ui.html'), encoding='utf-8') as f:
        template = f.read()

    global LANG
    stem, ext = os.path.splitext(out)
    for LANG, target in (('ru', out), ('en', stem + '.en' + ext)):
        items = compare(old, new)
        codes = {tr(v): k for k, v in NATIONS.items()}
        add_icons(new.root, items, [(codes.get(i['nation'], i['nation']), i['tag']) for i in items])
        data = json.dumps({'lang': LANG, 'versions': versions, 'vehicles': items},
                          ensure_ascii=False).replace('<', '\\u003c')
        with open(target, 'w', encoding='utf-8') as f:
            f.write(template.replace('/*DATA*/null', data))
        new_count = sum(i['status'] == 'new' for i in items)
        print('%d new, %d changed -> %s' % (new_count, len(items) - new_count, target))
    export_new(new, items, os.path.join(lists, 'added_vehicles.txt'))  # items are English here

if __name__ == '__main__':
    main()
