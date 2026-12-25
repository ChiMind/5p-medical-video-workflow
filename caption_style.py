"""5P 样片坐标，按最终显示画布短边等比缩放。"""
def style(width, height):
    if min(width,height)<=0:
        raise ValueError("画布尺寸无效")
    def px(x):
        return max(1,(x*min(width,height)+360)//720)
    return dict(zh=px(56),en=px(30),zh_outline=px(3),en_outline=px(2),
                zh_step=px(64),en_step=px(38),gap=px(60),
                bottom=px(50),band=px(280),limit=width-2*px(45))

def draw_block(image,cn,en,zh_font,en_font):
    from PIL import ImageDraw
    width,height=image.size
    s=style(width,height)
    if (zh_font.size,en_font.size)!=(s['zh'],s['en']):
        raise ValueError("字号与目标画布不匹配")
    d=ImageDraw.Draw(image)
    y=height-s['bottom']-(len(en)-1)*s['en_step']
    start=y-s['gap']-(len(cn)-1)*s['zh_step']
    for lines,font,key,top in [(cn,zh_font,'zh',start),(en,en_font,'en',y)]:
        for i,line in enumerate(lines):
            point=(width//2,top+i*s[key+'_step'])
            opts=dict(font=font,anchor='mm',stroke_width=s[key+'_outline'])
            l,t,r,b=d.textbbox(point,line,**opts)
            if font.getlength(line)>s['limit'] or l<0 or r>width or t<height-s['band'] or b>height:
                raise ValueError("请按语义拆分字幕，禁止缩小字号")
            d.text(point,line,fill='white',stroke_fill='#101010',**opts)

if __name__=='__main__':
    import sys,json
    w,h=map(int,sys.argv[1:])
    s=style(w,h)
    print(json.dumps(s))
