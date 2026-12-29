class FloatingProcessor extends HTMLElement {
  connectedCallback() {
    const canvas = document.createElement('canvas')
    canvas.width = 960
    canvas.height = 400
    this.replaceChildren(canvas)
    const c = canvas.getContext('2d')
    c.translate(480, 200)
    c.scale(2.1, 2.1)
    c.lineJoin = c.lineCap = 'round'
    const {sin, cos} = Math, tau = 2 * Math.PI, cyan = '#73faff', pink = '#ff8cde', purple = '#b391ff'
    function path(points,color,width=1,fill=false){
     c.beginPath()
     for(const [x,y] of points)c.lineTo(x,y)
     if(fill){c.closePath();c.fillStyle=color;c.fill()}
     else{c.strokeStyle=color;c.lineWidth=width;c.stroke()}
    }
    function oval(x,y,w,h,color){
     c.beginPath();c.ellipse(x,y,w,h,0,0,tau);c.fillStyle=color;c.fill()
    }
    function glow(x,y,r,color){
     const g=c.createRadialGradient(x,y,0,x,y,r)
     g.addColorStop(0,color);g.addColorStop(1,'transparent')
     oval(x,y,r,r,g)
    }
    function gradient(a,b,x=150,y=0){
     const g=c.createLinearGradient(-x,-y,x,y)
     g.addColorStop(0,a);g.addColorStop(1,b);return g
    }
    function processor(t){
     const h=sin(t*2)*6, angle=.76+.18*sin(t)
     const project=(x,y,z)=>[x*cos(angle)-y*sin(angle),.48*(x*sin(angle)+y*cos(angle))+z+h]
     const square=(r,z)=>[[-r,-r],[r,-r],[r,r],[-r,r],[-r,-r]].map(([x,y])=>project(x,y,z))
     glow(0,10,100,'#643cf696')
     for(let s of [-1,1])for(let i=-2;i<=2;i++){
      const line=[[s*42,12*i],[s*98,12*i],[s*(127+4*i),24*i],[s*(205-14*Math.abs(i)),24*i]]
      path(line,'#5e5797',1)
      const a=((t*.75+i*.22+2)%1)*3,k=Math.floor(a),p=line[k],q=line[k+1]
      glow(p[0]+(q[0]-p[0])*(a-k),p[1]+(q[1]-p[1])*(a-k),6,s===1?pink:cyan)
     }
     for(let z of [30,10,-10]){
      const face=square(57,z),base=square(57,z+10)
      for(let i=1;i<=2;i++)path([face[i],base[i],base[i+1],face[i+1]],i===1?'#56458a':'#231d46',1,true)
      path(face,gradient('#454576','#14162b',55,30),1,true)
      c.shadowBlur=13;c.shadowColor=purple
      path(face,gradient(cyan,pink,60),1.8)
      c.shadowBlur=0
     }
     for(let x=-40;x<=40;x+=8)for(let s of [-1,1]){
      path([project(x,48*s,-10),project(x,55*s,-10)],'#ac9bea',2)
      path([project(48*s,x,-10),project(55*s,x,-10)],'#ac9bea',2)
     }
     path(square(40,-11),'#100e2c',1,true)
     path(square(40,-11),purple,1.4)
     c.shadowBlur=16;c.shadowColor=cyan
     path([[0,-24],[11,-4],[25,0],[6,6],[0,24],[-9,7],[-24,0],[-7,-6]].map(([x,y])=>project(x,y,-12)),cyan,1,true)
    }

    const reduced = matchMedia('(prefers-reduced-motion: reduce)')
    const draw = now => {
      c.clearRect(-240, -100, 480, 200)
      processor(reduced.matches ? 1 : now / 1000)
      if (!reduced.matches) this.frame = requestAnimationFrame(draw)
    }
    this.observer = new IntersectionObserver(([entry]) => {
      cancelAnimationFrame(this.frame)
      if (entry.isIntersecting) draw(performance.now())
    })
    this.observer.observe(this)
  }

  disconnectedCallback() {
    this.observer.disconnect()
    cancelAnimationFrame(this.frame)
  }
}
customElements.define('floating-processor', FloatingProcessor)
