import zipfile,re,sys,csv,html,os
def col(ref):
    n=0
    for ch in re.match(r'[A-Z]+',ref).group(): n=n*26+ord(ch)-64
    return n-1
def sheets(path):
    z=zipfile.ZipFile(path)
    ss=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        x=z.read('xl/sharedStrings.xml').decode()
        for si in re.findall(r'<(?:\w+:)?si>(.*?)</(?:\w+:)?si>',x,re.S):
            ss.append(html.unescape(''.join(re.findall(r'<(?:\w+:)?t[^>]*>(.*?)</(?:\w+:)?t>',si,re.S))))
    names=re.findall(r'<(?:\w+:)?sheet\b[^>]*?name="([^"]+)"',z.read('xl/workbook.xml').decode())
    for i,n in enumerate(names,1):
        x=z.read(f'xl/worksheets/sheet{i}.xml').decode()
        rows=[]
        for r in re.findall(r'<(?:\w+:)?row\b[^>]*>(.*?)</(?:\w+:)?row>',x,re.S):
            vals={}
            for c in re.finditer(r'<(?:\w+:)?c\b([^>]*?)(?:/>|>(.*?)</(?:\w+:)?c>)',r,re.S):
                attrs,body=c.group(1),c.group(2) or ''
                ref=re.search(r'r="([A-Z]+)\d+"',attrs).group(1)
                t=re.search(r't="(\w+)"',attrs)
                t=t.group(1) if t else ''
                if t=='s':
                    v=ss[int(re.search(r'<(?:\w+:)?v>(.*?)</',body).group(1))]
                elif t=='inlineStr':
                    v=html.unescape(''.join(re.findall(r'<(?:\w+:)?t[^>]*>(.*?)</(?:\w+:)?t>',body,re.S)))
                else:
                    m=re.search(r'<(?:\w+:)?v>(.*?)</',body,re.S); v=html.unescape(m.group(1)) if m else ''
                vals[col(ref)]=v
            if vals: rows.append([vals.get(k,'') for k in range(max(vals)+1)])
        yield n,rows
src,out=sys.argv[1],sys.argv[2]
os.makedirs(out,exist_ok=True)
for n,rows in sheets(src):
    fn=os.path.join(out,re.sub(r'\W+','_',n)+'.csv')
    with open(fn,'w',newline='') as f: csv.writer(f).writerows(rows)
    print(fn,len(rows))
