import zipfile,glob,os,sys,gettext,collections
old,new=sys.argv[1:3]
OUT=os.path.join(os.path.dirname(os.path.abspath(__file__)),'output','diff')
os.makedirs(OUT,exist_ok=True)
def index(root):
    d={}
    for p in glob.glob(glob.escape(root)+'/res/packages/*.pkg'):
        for i in zipfile.ZipFile(p).infolist():
            if not i.is_dir(): d[i.filename]=(i.CRC,i.file_size)
    return d
a,b=index(old),index(new)
add=sorted(set(b)-set(a)); rem=sorted(set(a)-set(b)); ch=sorted(k for k in set(a)&set(b) if a[k]!=b[k])
for n,l in (('added',add),('removed',rem),('changed',ch)):
    open(os.path.join(OUT,n+'.txt'),'w').write('\n'.join(l))
    print(n,len(l))
pk=lambda r:{os.path.basename(p) for p in glob.glob(glob.escape(r)+'/res/packages/*.pkg')}
print('new pkgs',sorted(pk(new)-pk(old)))
veh=lambda l:[k for k in l if k.startswith('scripts/item_defs/vehicles/') and k.endswith('.xml') and k.count('/')==4 and not k.endswith(('list.xml','customization.xml'))]
print('NEW VEHICLES',veh(add)); print('CHANGED VEHICLES',len(veh(ch)),veh(ch)); print('REMOVED',veh(rem))
def mo(p):
    try: return gettext.GNUTranslations(open(p,'rb'))._catalog
    except Exception as e: return {}
out=[]
for p in glob.glob(glob.escape(new)+'/res/text/lc_messages/*.mo'):
    n=os.path.basename(p); o=mo(os.path.join(old,'res/text/lc_messages',n))
    for k,v in mo(p).items():
        if k and k not in o: out.append(f'{n}\t{k}\t{v!r}')
open(os.path.join(OUT,'new_strings.txt'),'w').write('\n'.join(sorted(out)))
print('new strings',len(out))
print(collections.Counter(x.split('\t')[0] for x in out).most_common(15))
