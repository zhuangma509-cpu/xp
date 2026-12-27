"""Report figure from actual active edges."""
import os,tempfile
from pathlib import Path

def chart(out,d):
    with tempfile.TemporaryDirectory() as temp:
        os.environ['MPLCONFIGDIR']=temp
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
        from matplotlib.font_manager import FontProperties
        import numpy as np
        path=Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
        fp=FontProperties(fname=str(path))
        blue='#145789'; teal='#00867B'; orange='#BF4A14'; ink='#142A3C'; muted='#456072'
        plt.rcParams.update({'font.size':10,'text.color':ink,'axes.edgecolor':'#D2DFE7',
                             'xtick.color':muted,'ytick.color':muted})
        fig=plt.figure(figsize=(12,7.6),facecolor='white')
        fig.text(.025,.936,'单阵列连续发射后，写回顺序决定最后 14 拍',fontsize=19,fontproperties=fp,color=ink)
        fig.text(.025,.892,'教师样例 0  ·  sync350 BASE2  ·  读写与发射重叠 192 拍  ·  每个色块表示采样沿上的有效事件',
                 fontsize=11,fontproperties=fp,color=muted)
        ax=fig.add_axes([.143,.523,.815,.318])
        labels=['外部读','QK 发射','PV 发射','QK 交付','Softmax 交付','PV 交付','归一化接收','内部生成','顺序写回']
        inc=[lambda a:a['en'] and not a['write'],lambda a:a['fire'] and a['fire_tag']<16,
             lambda a:a['fire'] and a['fire_tag']>=16,lambda a:a['pop'] and a['pop_tag']<16,
             lambda a:a['sv'],lambda a:a['pop'] and a['pop_tag']>=16,lambda a:a['take'],lambda a:a['wr'],lambda a:a['retire']]
        cols=[blue,teal,teal,'#42999B',orange,'#42999B','#3E799F',blue,orange]
        for i,fn in enumerate(inc):
            bits=np.array([int(bool(fn(r))) for r in d])
            edges=np.diff(np.r_[0,bits,0])
            bars=[(s+.5,e-s) for s,e in zip(np.flatnonzero(edges>0),np.flatnonzero(edges<0))]
            ax.broken_barh(bars,(i-.31,.62),facecolors=cols[i])
        ticks=[1,36,77,127,164,193,210,254,291,322,350]
        ax.set_xlim(.5,350.5); ax.set_xticks(ticks); ax.set_yticks(range(9),labels,fontproperties=fp)
        ax.set_ylim(8.65,-.65); ax.set_axisbelow(True); ax.grid(axis='x',color='#DDE5E9',lw=.7)
        ax.tick_params(length=0,pad=7)
        left=fig.add_axes([.143,.108,.362,.285]); right=fig.add_axes([.609,.108,.349,.285])
        left.set_title('每拍实际累加的 PE 数',loc='left',fontproperties=fp,fontsize=13,pad=10)
        t=np.arange(1,351); mac=[a['mac'] for a in d]
        left.fill_between(t,mac,step='mid',color=teal,alpha=.15)
        left.plot(t,mac,color=teal,lw=2)
        left.set_xticks([1,37,100,200,306,350]); left.set_yticks([0,16,32,48,64]); left.set_xlim(1,350);left.set_ylim(0,69)
        left.text(168,38,'64 个 PE 满载 242 拍',fontproperties=fp,fontsize=11,ha='center')
        left.text(168,25,'全帧 16,384 MAC',fontproperties=fp,fontsize=11,ha='center')
        left.set_xlabel('接受 start 的上升沿为第 1 拍',fontproperties=fp)
        right.set_title('生成顺序与地址顺序',loc='left',fontproperties=fp,fontsize=13,pad=10)
        created=sorted((v['incoming'],v['cycle']) for v in d if v['wr'])
        committed=sorted((v['z'],v['cycle']) for v in d if v['retire'])
        right.scatter(*zip(*created),s=12,c=blue,label='内部生成',zorder=4)
        right.plot(*zip(*committed),color=orange,lw=2,label='严格提交')
        right.set_xticks([0,16,35,48,63]); right.set_yticks([210,250,290,322,350]);right.set_xlim(-1,64); right.set_ylim(201,362)
        right.set_xlabel('每 8 个输出字一组，按行编号 z',fontproperties=fp)
        right.legend(prop=fp,loc='lower right',frameon=False)
        right.scatter([35],[322],s=46,facecolor=orange,edgecolor='white',zorder=5)
        right.annotate('322 拍到齐，余 28 笔',xy=(35,322),xytext=(1,341),fontproperties=fp,fontsize=10,
                       arrowprops=dict(arrowstyle='->',color=orange),color=orange)
        for a in (left,right):
            a.grid(axis='y',color='#DDE5E9',lw=.7); a.set_axisbelow(True); a.tick_params(length=0,pad=5)
        for a in (ax,left,right): a.spines[['right','top']].set_visible(False)
        assert sum(x==64 for x in mac)==242
        fig.savefig(out/'schedule.png',dpi=160)
        fig.savefig(out/'schedule.svg',metadata={'Date':None})
        plt.close(fig)
