from pathlib import Path
from tempfile import TemporaryDirectory
import os,csv

def plot(out,runs):
    with TemporaryDirectory() as tmp:
        os.environ['MPLCONFIGDIR']=tmp
        import matplotlib as mpl
        mpl.use('Agg')
        from matplotlib import pyplot as plt
        from matplotlib.font_manager import FontProperties
        from matplotlib.lines import Line2D
        font='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
        if not Path(font).exists():
            raise RuntimeError('Install Noto Sans CJK')
        mpl.rcParams.update({'font.family':FontProperties(fname=font).get_name(),'font.size':10,
          'axes.spines.right':False,'axes.spines.top':False,'axes.spines.left':False,
          'axes.labelcolor':'#29384b','ytick.color':'#29384b','xtick.color':'#29384b',
          'text.color':'#172d46','axes.edgecolor':'#afbfce','axes.unicode_minus':False,
          'svg.hashsalt':'sm2-350'})
        q,p,a,r,v='#395e92','#067c75','#bf6412','#c13c27','#88b7d3'
        fig=plt.figure(figsize=(13.2,7.6))
        fig.text(.07,.935,'两路指数仍赶得上 PV，借阵列求和则多占 32 拍',fontsize=21,weight='bold')
        fig.text(.07,.887,'固定 8×8 · BASE2 · 同一行序与后端      每条短线表示一次有效采样，橙色为历史缩放因子 α',fontsize=11)
        left,right=.19,.945
        ax=fig.add_axes([left,.53,right-left,.30])
        def ticks(name,field,y):
            for typ,color in [('P',p),('A',a)]:
                t=[s['t'] for s in runs[name] if field in s and (s[field][0]==typ if field=='exp' else typ=='P')]
                ax.vlines(t,y-.30,y+.30,color=color,lw=1.6 if field=='exp' else 1.5)
        for name,y in [('independent',3),('serial2',1)]:
            ticks(name,'exp',y)
            ticks(name,'sm',y-1)
        for t in [164,228]:
            ax.axvline(t,color=q,ls='--',lw=1)
        ax.text(162,3.5,'164  首组 PV',ha='right',color=q)
        ax.text(228,3.5,'228  次组 PV',ha='right',color=q)
        ax.set_yticks(range(4),['2 路 · 交付 P 行','2 路 · 接收指数','8 路 · 交付 P 行','8 路 · 接收指数'])
        ax.set_xticks([82,100,120,140,164,180,200,217,228])
        ax.set_xlim(76,235); ax.set_ylim(-.65,3.95); ax.tick_params(axis='y',length=0)
        ax.set_axisbelow(True); ax.grid(axis='x',color='#e5edf2')
        ax.text(155.6,.0,'154',va='center',color='#095d58',fontsize=9)
        ax.text(222.8,.0,'222',va='center',color='#095d58',fontsize=9)
        ax2=fig.add_axes([left,.149,right-left,.255])
        for name,y in [('independent',2),('borrow8',1),('borrow2',0)]:
            for op,color in [('Q',q),('V',v),('R',r)]:
                ax2.broken_barh([(s['t']-.5,1) for s in runs[name] if s.get('fire',[''])[0]==op],
                                (y-.26,.52),facecolor=color,edgecolor='none')
            finish=len(runs[name]); last=max(s['t'] for s in runs[name] if 'fire' in s)
            ax2.plot([last+.5,finish],[y,y],color='#75879b',lw=1.2)
            ax2.scatter([finish],[y],s=33,color='#172d46',zorder=10)
            ax2.text(finish+4,y,str(finish),va='center')
        ax2.set_yticks([2,1,0],['独立或分时','8 路 · 借阵列','2 路 · 借阵列'])
        ax2.set_xticks([36,100,164,196,228,260,291,323,350,382])
        ax2.set_xlim(32,403); ax2.set_ylim(-.53,2.57); ax2.tick_params(axis='y',length=0)
        ax2.grid(axis='x',color='#e5edf2'); ax2.set_axisbelow(True)
        ax2.legend([Line2D([],[],lw=7,color=c) for c in (q,v,r,'#75879b')],
                   ['QK 发射','PV 发射','额外求和发射','排空、归一化与提交尾部'],
                   loc='lower left',bbox_to_anchor=(0,1),ncol=4,frameon=False,borderaxespad=0)
        fig.text(.07,.046,'横轴均为接受 start 起的拍号。上图为 RTL 校准窗口，下图的借阵列为周期模型，已用同一 wave.sv 验证阵列端口。',fontsize=10)
        fig.savefig(out/'timing.png',dpi=170)
        fig.savefig(out/'timing.svg',metadata={'Date':None})
        fig.savefig(Path(tmp)/'preview.png',dpi=95)
        plt.close(fig)
