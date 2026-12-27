"""Rebuild both research charts. Run with the local fpga environment and python3 -B."""
import os, csv, json, tempfile, hashlib
from pathlib import Path
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
CACHE=tempfile.TemporaryDirectory(dir=HERE)
os.environ['MPLCONFIGDIR']=CACHE.name
import matplotlib as mpl
mpl.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.ticker import StrMethodFormatter
from matplotlib.patches import Rectangle
from matplotlib.font_manager import fontManager
from fontTools.ttLib import TTCollection

for weight in ['Regular','Bold']:
    # Linux Noto TTC stores Japanese first. Select the actual Simplified Chinese face.
    col=TTCollection(f'/usr/share/fonts/opentype/noto/NotoSansCJK-{weight}.ttc',lazy=True)
    font=next(f for f in col.fonts if f['name'].getDebugName(1)=='Noto Sans CJK SC')
    path=Path(CACHE.name)/(weight+'.otf')
    font.save(str(path));col.close()
    fontManager.addfont(path)
mpl.rcParams.update({'font.family':'Noto Sans CJK SC','font.size':11,'axes.unicode_minus':False,
                     'axes.spines.top':False,'axes.spines.right':False,'axes.spines.left':False,
                     'axes.spines.bottom':False,'axes.labelcolor':'#365169','text.color':'#142f45',
                     'xtick.color':'#3e596e','ytick.color':'#3e596e','xtick.major.size':0,
                     'ytick.major.size':0,'axes.axisbelow':True,'figure.dpi':110,'savefig.dpi':200})
NAVY='#122f47';NOTE='#49667b';GRID='#dce6ed';TEAL='#007d72';BLUE='#2465a8';AMBER='#c15716'
def csvrows(path):
    with path.open(encoding='utf8',newline='') as f:return list(csv.DictReader(f))
def label(fig,x,y,text,size=11,color=NAVY,bold=False,ha='left'):
    return fig.text(x,y,text,fontsize=size,ha=ha,va='center',fontweight='bold' if bold else 'normal',color=color)
def save(fig,name):
    fig.canvas.draw()
    fig.savefig(HERE/(name+'.png'),facecolor='white',metadata={'Software':'Matplotlib'})
    plt.close(fig)
def schedule(pair):
    # z=4*row+column slice. Each packet carries eight UQ8.8 words.
    single=[4*r+s for s in range(4) for r in range(8)]
    dual=[16*g+4*r+2*b+c for g in range(2) for b in range(2) for r in range(4) for c in range(2)]
    order=single+[32+v for v in (dual if pair else single)]
    assert sorted(order)==list(range(64))
    first=197 if pair else 210
    g=first+np.arange(64)*2
    arriving=g[np.argsort(order)]
    prev=193;w=[]
    for t in arriving:
        prev=max(prev+1,int(t));w.append(prev)
    d=json.loads((ROOT/'results/guard6/full/pass.json').read_text())
    timing={row['name']:row for row in csvrows(ROOT/'arch/verify/timing.csv')}
    rec=timing['d6qpsl_pair' if pair else 'd16']
    issue=int(rec['first_issue'])
    assert (issue+255,first,arriving[35],g[-1],w[-1])==tuple(int(rec[k]) for k in ('last_issue','first','z35','last_prod','done'))
    if pair:assert (first,order,w)==(d['first'],d['order'],d['writes'])
    else:assert (w[0],w[-1],arriving[35])==(210,350,322)
    trace=ROOT/'integration'/('vl' if pair else 'basevl')/'trace.log'
    if trace.exists():
        assert [int(r.split()[3]) for r in trace.read_text().splitlines()[:256] if r.split()[4]=='1']==w
    return dict(issue=issue,arrival=arriving,writes=np.array(w),order=order)
def flow():
    data=[schedule(False),schedule(True)]
    fig=plt.figure(figsize=(14,6.55))
    label(fig,.034,.943,'同一套 8×8 阵列，整核从 350 拍降至 323 拍',19,bold=True)
    label(fig,.966,.941,'首包提前 13 拍   +   消除尾部 14 拍',13,TEAL,True,'right')
    ax=fig.add_axes([.135,.707,.835,.147])
    ax.set(xlim=(32,295),ylim=(-.55,1.55),xticks=[],yticks=[])
    for k,d in enumerate(data):
        x=d['issue'];y=1-k
        ax.text(31,y,['sync350','guard6'][k],ha='right',va='center',weight='bold',fontsize=12)
        for j,(count,width,col,caption) in enumerate([(4,32,'#d4e4f6','QK    4 × 32 拍'),
                   (8,8,'#d1ebe6','前 8 行 PV    单 V'),
                   (8,8,('#a5d8ce' if k else '#d1ebe6'),('后 8 行 PV    双 V' if k else '后 8 行 PV    单 V'))]):
            for b in range(count):
                ax.add_patch(Rectangle((x+b*width-.5,y-.34),width-.4,.68,fc=col,ec='none'))
            ax.text(x+(count*width-1)/2,y,f'{caption}   ·   {x}–{x+count*width-1}',ha='center',va='center',weight='bold',fontsize=10.4,bbox=dict(facecolor=col,edgecolor='none',pad=.4))
            x+=count*width
    label(fig,.034,.638,'输出包编号',11,NAVY,True)
    label(fig,.136,.638,'每包 8 字，每 2 拍生成 1 包，按编号 0–63 严格写回',10.7,NOTE)
    fig.add_artist(plt.Line2D([.690,.718],[.638,.638],transform=fig.transFigure,lw=2.1,color=TEAL))
    label(fig,.727,.638,'顺序写回',10.7,TEAL,True)
    fig.add_artist(plt.Line2D([.839],[.638],transform=fig.transFigure,marker='o',markersize=6,color=BLUE))
    label(fig,.851,.638,'内部生成',10.7,BLUE,True)
    for k,d in enumerate(data):
        rect=[.066+k*.488,.171,.41,.403]
        ax=fig.add_axes(rect)
        a,w=d['arrival'],d['writes']
        ax.set(xlim=(190,355),ylim=(-3,68),yticks=[0,16,32,48,63],xticks=[200,225,250,275,300,325,350])
        ax.tick_params(axis='both',pad=7,labelsize=10)
        ax.grid(axis='y',color=GRID,linewidth=.8)
        ax.grid(axis='x',color='#edf1f4',linewidth=.65)
        if not k:
            ax.axvspan(a.max(),w[-1],color='#fae8d9',alpha=1,zorder=0)
            ax.axvline(a.max(),color=AMBER,linestyle=(0,(3,2)),lw=1)
        else:
            ax.axvline(w[-1],color=TEAL,linestyle=(0,(3,2)),lw=1)
        y=np.arange(64)
        ax.plot(w,y,color=TEAL,lw=2.1,zorder=3,marker='o',ms=2.5)
        ax.scatter(a,y,s=19,color=BLUE,zorder=4,edgecolor='white',linewidth=.48)
        ax.scatter([a[35]],[35],s=49,fc='white',ec=AMBER,lw=1.8,zorder=6)
        ax.annotate(f'包 35 · {a[35]} 拍',xy=(a[35],35),xytext=((310 if not k else 298),23),
                    color=AMBER,weight='bold',ha='center',va='center',fontsize=10.5,
                    bbox=dict(facecolor='white',edgecolor='none',pad=1.5),
                    arrowprops=dict(arrowstyle='-',color=AMBER,lw=1.1,shrinkB=5),zorder=6)
        if not k:
            ax.annotate('尾部 14 拍',xy=(343,9),xytext=(313,9),color=AMBER,weight='bold',ha='right',va='center',
                        arrowprops=dict(arrowstyle='->',color=AMBER,lw=1.1))
        else:
            ax.text(329,42,'尾部\n0 拍',fontsize=11,color=TEAL,weight='bold',va='center')
        for xx,yy,ss in [(a[0]+9,6,str(a[0])),(w[-1]-4,65.7,str(w[-1]))]:
            ax.text(xx,yy,ss,color=TEAL,ha='center',va='center',weight='bold',fontsize=9.7,
                    bbox=dict(facecolor='white',edgecolor='none',pad=.55),zorder=8)
        if not k:
            ax.text(332,65.7,'336',color=AMBER,ha='center',va='center',weight='bold',fontsize=9.7,
                    bbox=dict(facecolor='white',edgecolor='none',pad=.55),zorder=8)
        label(fig,rect[0],.061,['sync350    后半包序  32、36、40、44…','guard6    后半包序  32、33、36、37…'][k],11.2,NAVY,True)
        label(fig,rect[0]+rect[2],.061,'拍号',10.6,NOTE,False,'right')
    save(fig,'flow')

def cost():
    source=ROOT/'results/index.csv'
    rows=[r for r in csvrows(source) if r['Slice'] and r['cycles'] and r['sta'] in ('PASS','FAIL')]
    byname={r['name']:r for r in rows}
    assert len(rows)==len(byname)
    for r in rows:
        assert bool(r['dcp']) and ((min(float(r[k]) for k in ('WNS','WHS','WPWS'))>=0)==(r['sta']=='PASS'))
    modes={'base2':('BASE2',BLUE),'curve10':('Curve10','#9b6a21'),'u10':('u10','#ad487a'),
           'curve10_u10':('Curve10 + u10','#7460aa'),'wide':('Wide','#b94c25'),'wide_eq':('Wide 全等峰修正',TEAL)}
    assert set(r['mode'] for r in rows)<=set(modes)
    # Equal spacing is categorical. Within a cycle column, displace neighbors only horizontally.
    ticks=sorted(set(int(r['cycles']) for r in rows))
    focus=['B8','B2','exact321','guard4','guard6','slim']
    focus += [n for n in ['exact320','rapid','wide320','test320'] if n in byname][:2]
    fig=plt.figure(figsize=(14,6.5))
    label(fig,.035,.945,'计算拍数与实现后的 Slice 占用',19,bold=True)
    label(fig,.965,.945,f'裸核 OOC    ·    14 ns    ·    重开检查点    ·    {len(rows)} 个结果',11.5,NOTE,False,'right')
    for xpos,(tag,co) in zip([.043,.172,.301,.397,.569,.675],modes.values()):
        fig.add_artist(plt.Line2D([xpos],[.848],marker='o',ms=7,transform=fig.transFigure,color=co))
        label(fig,xpos+.013,.848,tag,10.4,co,True)
    label(fig,.963,.848,'●  STA 通过    ×  未通过',10.5,NAVY,True,'right')
    ax=fig.add_axes([.080,.164,.585,.614])
    low=100*((min(int(r['Slice']) for r in rows)-110)//100)
    high=100*((max(int(r['Slice']) for r in rows)+164)//100)
    ax.set(xlim=(-.65,len(ticks)-.35),ylim=(low,high),xticks=range(len(ticks)),xticklabels=ticks)
    ax.set_yticks(np.arange((low+199)//200*200,high+1,200))
    ax.yaxis.set_major_formatter(StrMethodFormatter('{x:,.0f}'))
    ax.tick_params(axis='both',pad=8)
    ax.grid(axis='y',c=GRID,lw=.8)
    label(fig,.036,.801,'Slice',10.8,NOTE,True)
    dots=[]
    for ix,cyc in enumerate(ticks):
        if ix%2==0:ax.axvspan(ix-.49,ix+.49,color='#f5f8fa',zorder=0)
        group=sorted([r for r in rows if int(r['cycles'])==cyc],key=lambda r:int(r['Slice']))
        # Use display-space collision distances so future points use the same categorical axis.
        cluster=[]
        for row in group:
            v=int(row['Slice'])
            if not cluster or v-int(cluster[-1][-1]['Slice'])>(high-low)*.059:cluster.append([])
            cluster[-1].append(row)
        for subset in cluster:
            width=min(.83,.325*(len(subset)-1))
            radii=np.array([2.1 if r['name'] in focus else 1.25 if r['sta']=='FAIL' else 1 for r in subset])
            pos=np.r_[0,np.cumsum(radii[:-1]+radii[1:])]
            xs=width*(pos/pos[-1]-.5) if len(pos)>1 else [0.]
            for offset,r in zip(xs,subset):
                x=ix+offset;y=int(r['Slice']);co=modes[r['mode']][1];ok=r['sta']=='PASS'
                key=r['name'] in focus
                # Coordinates are converted to points, independent of PNG resolution.
                px,py=ax.transData.transform((x,y))*72/fig.dpi
                rad=8.7 if key and ok else 5.3 if not ok else 4.1
                left,bottom,right,top=ax.bbox.extents*72/fig.dpi
                assert left+rad < px < right-rad and bottom+rad < py < top-rad
                for other,ox,oy,other_rad in dots:
                    if (px-ox)**2+(py-oy)**2 < (rad+other_rad)**2:
                        print('Check closely spaced points:',r['name'],other)
                dots.append((r['name'],px,py,rad))
                if key:
                    num=focus.index(r['name'])+1
                    if ok:
                        ax.scatter(x,y,s=265,marker='o',c=co,lw=1,ec='white',zorder=4)
                        ax.text(x,y,str(num),weight='bold',ha='center',va='center',color='white',fontsize=9.5,zorder=5)
                    else:
                        ax.scatter(x,y,s=92,marker='x',c=co,lw=2.2,zorder=4)
                        ax.annotate(str(num),(x,y),xytext=(0,-15),textcoords='offset points',weight='bold',color=co,ha='center',fontsize=9)
                elif ok:
                    ax.scatter(x,y,s=60,c=co,marker='o',ec='white',lw=.7,zorder=3)
                else:ax.scatter(x,y,s=87,c=co,marker='x',lw=2.3,zorder=3)
    label(fig,.367,.060,'计算拍数（按已实现的周期分组，同拍近邻横向错开）',10.5,NOTE,False,'center')
    tx=.708
    label(fig,tx,.752,'重点版本',11.5,NAVY,True)
    for x,txt in [(.839,'拍数'),(.899,'Slice'),(.968,'WNS / ns')]:
        label(fig,x,.752,txt,10.2,NOTE,True,'right')
    gap=.538/len(focus)
    for i,n in enumerate(focus):
        row=byname[n];y=.703-(i+.5)*gap;co=modes[row['mode']][1]
        fig.add_artist(plt.Line2D([tx-.004,.972],[y+gap/2,y+gap/2],transform=fig.transFigure,lw=.65,color=GRID))
        fig.add_artist(plt.Line2D([tx+.005],[y],marker='o',markersize=15,transform=fig.transFigure,color=co))
        label(fig,tx+.005,y,str(i+1),9.2,'white',True,'center')
        label(fig,tx+.021,y,n,10.4,co,True)
        label(fig,.839,y,row['cycles'],10.5,NAVY,False,'right')
        label(fig,.899,y,f"{int(row['Slice']):,}",10.5,NAVY,False,'right')
        label(fig,.968,y,f"{float(row['WNS']):+.3f}",10.5,AMBER if row['sta']=='FAIL' else NAVY,False,'right')
    label(fig,tx,.093,'目标周期一致，未计片内八库外壳。',10.2,NOTE)
    save(fig,'cost')
    print('index',hashlib.sha256(source.read_bytes()).hexdigest(),len(rows),'results',focus)
if __name__=='__main__':
    flow();cost()
