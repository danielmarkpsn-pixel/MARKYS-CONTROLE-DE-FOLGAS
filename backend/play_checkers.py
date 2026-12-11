"""Brazilian 8x8 draughts: maximum capture, delayed removal and promotion."""
DIRS=((-1,-1),(-1,1),(1,-1),(1,1))
def initial():
    return [(-1 if i<24 else 1 if i>=40 else 0) if (i//8+i%8)%2 else 0 for i in range(64)]
def at(r,c):
    return r*8+c if 0<=r<8 and 0<=c<8 else -1
def chains(b,f,p,taken=()):
    out=[]
    for dr,dc in DIRS:
        r,c=f//8+dr,f%8+dc
        enemy=-1
        while at(r,c)>=0:
            j=at(r,c)
            v=b[j]
            if v:
                if v*p>0 or enemy>=0 or j in taken: break
                enemy=j
            elif enemy>=0:
                nxt=b.copy()
                nxt[f]=0
                nxt[j]=p
                for tail in chains(nxt,j,p,taken+(enemy,)):
                    out.append([(j,enemy)]+tail)
                if abs(p)==1: break
            elif abs(p)==1: break
            r+=dr
            c+=dc
    return out or [[]]
def legal(b,turn):
    captures=[]
    for f,p in enumerate(b):
        if p*turn>0:
            captures.extend((f,path) for path in chains(b,f,p) if path)
    if captures:
        maximum=max(len(path) for _,path in captures)
        return [(f,path) for f,path in captures if len(path)==maximum]
    moves=[]
    for f,p in enumerate(b):
        if p*turn<=0: continue
        for dr,dc in DIRS:
            if abs(p)==1 and dr!=-turn: continue
            r,c=f//8+dr,f%8+dc
            while at(r,c)>=0 and not b[at(r,c)]:
                moves.append((f,[(at(r,c),-1)]))
                if abs(p)==1: break
                r+=dr
                c+=dc
    return moves
def apply(b,move):
    f,path=move
    p=b[f]
    b=b.copy()
    b[f]=0
    for j,cap in path:
        if cap>=0: b[cap]=0
    if abs(p)==1 and j//8==(0 if p>0 else 7): p*=2
    b[j]=p
    return b
def replay(history):
    b=initial()
    turn=1
    for move in history:
        b=apply(b,move)
        turn=-turn
    return b,turn
