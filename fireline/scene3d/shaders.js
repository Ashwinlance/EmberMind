// How the graphics card colours each thing in the Realistic view (GLSL). The "state" picture holds one pixel per simulated
// cell: red = burnt, green = heat, blue = put out, alpha = firebreak. Everything below reads it and never changes it.
const HALF_CELLS = "32.";
const LOOK = `
uniform vec3 sun; uniform float t; uniform vec2 wind; uniform sampler2D stateT, lightT, layerT, patternT; uniform float layerOn;
const vec3 HAZE=vec3(.33,.42,.53);
vec3 skyAt(vec3 d){ float h=clamp(d.y,0.,1.), s=max(dot(d,sun),0.);
  vec3 c=mix(HAZE*1.05,vec3(.045,.135,.36),pow(h,.55)); return c+vec3(1.,.72,.42)*(.10*pow(s,6.)+.5*pow(s,220.)); }
vec3 haze(vec3 c, float d){ return mix(c,HAZE,1.-exp(-pow(d*.0036,1.6))); }
vec3 film(vec3 c){ c=(c*(2.51*c+.03))/(c*(2.43*c+.59)+.14); return pow(clamp(c,0.,1.),vec3(1./2.2)); }   // like a camera: soft highlights
vec4 stateAt(vec2 xz){ return texture2D(stateT,(xz+${HALF_CELLS})/64.); }
vec4 lightAt(vec2 xz){ return texture2D(lightT,(xz+${HALF_CELLS})/64.); }           // red = firelight from cells nearby, green = sunlight left under the smoke
`;

const SKY_V = `varying vec3 vD; void main(){ vD=position; vec4 p=projectionMatrix*mat4(mat3(viewMatrix))*vec4(position,1.); gl_Position=p.xyww; }`;
const SKY_F = LOOK + `varying vec3 vD; void main(){ vec3 d=normalize(vD); vec3 c=skyAt(d);
  if(d.y>.015){ vec2 p=d.xz/(d.y+.16)*.16+t*.0012; float n=texture2D(patternT,p).r*.68+texture2D(patternT,p*3.1+.4).g*.32, k=smoothstep(.50,.80,n);
    c=mix(c,mix(vec3(.80,.79,.77),vec3(.42,.46,.53),smoothstep(.62,.95,n)),k*smoothstep(.015,.22,d.y)*.85); }
  gl_FragColor=vec4(film(c),1.); }`;

const GROUND_V = `attribute float shade; varying vec2 vUv; varying float vShade, vDist; varying vec3 vN, vP;
void main(){ vUv=uv; vShade=shade; vN=normal; vP=position; vec4 p=modelViewMatrix*vec4(position,1.); vDist=length(p.xyz); gl_Position=projectionMatrix*p; }`;
// photo or painted map -> close-up detail by land cover -> sun, tree and smoke shadows -> data layer -> firebreak -> burnt ground -> embers -> firelight
const GROUND_F = LOOK + `
uniform sampler2D photoT, waterT, bumpT, coverT, shadowT; uniform float inBox;
varying vec2 vUv; varying float vShade, vDist; varying vec3 vN, vP;
void main(){
  vec3 c=texture2D(photoT,vUv).rgb; c*=c; c=mix(vec3(dot(c,vec3(.3,.59,.11))),c,1.10); vec3 N=normalize(vN);
  if(inBox<.5){ vec2 q=(vUv-.5)*3.; if(max(abs(q.x),abs(q.y))<.497) discard;
    float lit=clamp(dot(N,sun)/sun.y,0.,1.6)*vShade; c*=2.35*(vec3(.20,.25,.34)+vec3(.80,.70,.54)*lit); gl_FragColor=vec4(film(haze(mix(vec3(dot(c,vec3(.33))),c,.85),vDist)),1.); return; }
  vec2 m=vUv*64.; float near=1.-smoothstep(16.,64.,vDist);
  vec4 broad=texture2D(patternT,m*.23), fine=texture2D(patternT,m*.61+.37), tiny=texture2D(patternT,m*2.7+.11), li=lightAt(vP.xz);
  vec2 w=(broad.rg-.5)*1.1/64.;                                                    // wobble the cell edges (< 1 cell)
  float green=smoothstep(.90,1.12,sqrt(c.g/max(c.r,.001)));                         // dry-looking ground gets no forest floor
  vec4 cover=texture2D(coverT,vUv+w); cover.a+=cover.g*(1.-green)*.5; cover.r+=cover.g*(1.-green)*.5; cover.g*=green;   // how much grass, forest, scrub, rock
  float grass=mix(.45,1.50,fine.r*.50+fine.g*.25+tiny.g*.25), leaf=mix(.40,1.15,fine.b), rock=mix(.55,1.40,fine.r*.5+tiny.r*.5);
  float detail=dot(cover,vec4(grass,leaf,mix(leaf,grass,.55),rock))+1.-dot(cover,vec4(1.));
  c*=mix(1.,detail,.30+.70*near); c*=mix(vec3(1.),mix(vec3(1.12,.99,.80),vec3(.80,.98,.88),broad.r*.6+fine.r*.4),cover.r);
  if(near>0.){ vec4 b1=texture2D(bumpT,m*.61+.37), b2=texture2D(bumpT,m*2.7+.11); vec2 bump=mix(b1.rg+b2.rg-1.,(b1.ba-.5)*2.,cover.g+.4*cover.b);
    N=normalize(N+vec3(bump.x,0.,bump.y)*near*(.55+.5*cover.a)); }
  vec4 s=texture2D(stateT,vUv+w); float burnt=smoothstep(.30,.62,s.r);
  float lit=clamp(dot(N,sun)/sun.y,0.,1.7)*vShade*mix(texture2D(shadowT,vUv).r,1.,burnt*.7)*li.g;
  vec3 day=vec3(.20,.25,.34)+vec3(.80,.70,.54)*lit; c*=day*2.35;
  float wet=smoothstep(.35,.65,texture2D(waterT,vUv).r);
  if(wet>0.){ vec3 eye=normalize(cameraPosition-vP), wn=normalize(vec3(texture2D(bumpT,m*.9+t*.013).rg+texture2D(bumpT,m*1.7-t*.017).rg-1.,6.).xzy);
    float f=.04+.96*pow(1.-max(dot(wn,eye),0.),5.); vec3 r=reflect(-eye,wn); r.y=abs(r.y);
    c=mix(c,mix(vec3(.010,.040,.045)*(.6+lit),skyAt(r),f)+vec3(1.,.9,.7)*pow(max(dot(r,sun),0.),240.)*1.5,wet); }
  float L=texture2D(layerT,vUv).r*layerOn;
  c=mix(c,mix(vec3(.72,.55,.86),vec3(.20,.0,.32),L)*(.35+.65*day),step(.02,L)*(.25+.5*L));
  c=mix(c,vec3(.30,.19,.11)*(.55+.9*tiny.g)*day,smoothstep(.35,.6,s.a)*.94);
  vec3 ash=mix(vec3(.010,.009,.008),vec3(.13,.125,.12),smoothstep(.55,.95,fine.r*.55+tiny.g*.45))*day;
  c=mix(c,ash,burnt*.96);
  c=mix(c,vec3(.018,.085,.075)*(.35+1.1*tiny.g*fine.g*1.6)*day,smoothstep(.35,.6,s.b)*.62);        // put out: wet, blue-green tint
  float ember=smoothstep(.12,.7,s.g)*smoothstep(.56,.80,texture2D(patternT,m*1.1+vec2(0.,t*.006)).g*.7+tiny.r*.3+.12*s.g);
  c+=ember*vec3(3.2,.62,.07)*(.7+.3*sin(t*5.+m.x*7.+m.y*5.));
  c+=(li.r+s.g*.5)*vec3(1.,.27,.045)*(.30+.05*sin(t*9.+m.y*3.)+.04*sin(t*13.+m.x*4.))*(.45+.9*dot(c,vec3(.6))+.25*tiny.g);
  vec2 e=min(vUv,1.-vUv)*64.; c=mix(c,vec3(.9),(1.-smoothstep(.0,.10,min(e.x,e.y)))*.55);        // outline of the simulated box
  gl_FragColor=vec4(film(haze(c,vDist)),1.);
}`;

// plants: one upright picture each, always turned to the camera; from high above the picture of the crown from the top
const TREE_V = LOOK + `attribute vec3 at, tint; attribute vec4 look; uniform float bulk; varying vec2 vUv, q; varying vec3 vC, vSun; varying float vD, vFire, vL, vShade, vBurnt;
void main(){
  vec4 s=stateAt(at.xz); float burnt=smoothstep(.4,.6,s.r), kind=look.z, small=step(1.5,kind), h=look.x*mix(1.,bulk,.4), w=look.y*bulk;
  float gone=max(max(step(.5,s.a),step(.5,burnt)*small),step(2.5,kind)*step(30.,distance(cameraPosition,at)));   // tufts only close up
  vBurnt=burnt; if(gone>.5){ gl_Position=vec4(2.,2.,2.,1.); return; }
  vec3 eye=normalize(cameraPosition-at), right=normalize(vec3(eye.z,0.,-eye.x)), up=cross(eye,right); float above=kind>2.5?0.:smoothstep(.62,.80,eye.y)*(1.-burnt), flip=look.w<.5?-1.:1.;
  q=position.xy; float bend=position.y*position.y*h*(.05+.05*sin(t*(1.7+look.w)+at.x*1.3+at.z*.7+look.w*6.))*min(length(wind),12.)*.22*(1.-burnt);
  vec3 side=at+right*q.x*w+vec3(0.,1.,0.)*q.y*h*mix(1.,.8,burnt), top=at+vec3(0.,h*.6,0.)+right*q.x*w+up*(q.y*2.-1.)*w, p=mix(side,top,step(.5,above)); p.xz+=normalize(wind+1e-4)*bend;
  float col=burnt>.5?3.:min(kind,3.), row=kind>2.5?1.:step(.5,above); vUv=(vec2(col,row)+vec2(.5+.5*q.x*flip*.97,1.-.985*q.y))/vec2(4.,2.);
  vSun=vec3(dot(sun,right),dot(sun,mix(vec3(0.,1.,0.),up,above)),dot(sun,eye)); vFire=s.g; vShade=lightAt(at.xz).g;
  vL=texture2D(layerT,(at.xz+${HALF_CELLS})/64.).r*layerOn; vC=tint; vec4 v=modelViewMatrix*vec4(p,1.); vD=length(v.xyz); gl_Position=projectionMatrix*v; }`;
const TREE_F = LOOK + `uniform sampler2D treeT; varying vec2 vUv, q; varying vec3 vC, vSun; varying float vD, vFire, vL, vShade, vBurnt;
void main(){
  vec4 a=texture2D(treeT,vUv); float far=max(0.,log2(length(fwidth(vUv))*1024.)), tuft=step(.75,vUv.x)*step(.5,vUv.y), al=a.a*(1.+.35*far*(1.-tuft)); al=(al-.45)/max(fwidth(al),.05)+.5; if(al<.05) discard;
  float b=a.r/max(a.a,.02), leaf=a.g/max(a.a,.02); vec3 n=normalize(vec3(q.x*.95,(q.y-.45)*1.5,.7));
  float l=max(dot(n,vSun),0.); vec3 c=mix(mix(vec3(.10,.075,.055),vec3(.016,.014,.013),vBurnt),vC,leaf)*(.18+1.35*b)*(vec3(.30,.37,.46)+vec3(1.9,1.65,1.25)*l*vShade*(.40+.60*q.y));
  c=mix(c,mix(vec3(.42,.30,.52),vec3(.13,.0,.22),vL)*(.4+b),step(.02,vL)*(.25+.5*vL)); c+=vFire*vec3(.55,.13,.02)*(1.2-q.y)*(.3+b)*mix(1.,.22,vBurnt);
  gl_FragColor=vec4(film(haze(c,vD)),clamp(al,0.,1.)); }`;

// one small upright picture ("sprite") per flame; cells that are not burning are moved off screen
const FLAME_V = LOOK + `attribute vec3 at, seed; varying vec2 q; varying float vS, vG;
void main(){
  float g=stateAt(at.xz).g; q=position.xy; vS=seed.x*17.+seed.y*5.; vG=g; if(g<.08){ gl_Position=vec4(2.,2.,2.,1.); return; }
  float far=clamp(-(modelViewMatrix*vec4(at,1.)).z*.021,1.,1.8);                   // drawn larger from far away, like the vehicles
  float grow=(.80+.30*sin(t*(3.+seed.z*3.)+seed.x*40.))*far, h=(.34+.85*g*g)*(.50+.75*seed.y*seed.y)*grow, wd=(.20+.24*g)*(.7+.6*seed.z)*far;
  vec3 p=at+vec3(seed.x-.5,0.,seed.z-.5)*1.0; float up=q.y+.03; p.xz+=wind*up*up*h*.06; p.y+=up*h-.05;       // flames lean with the wind
  vec4 v=modelViewMatrix*vec4(p,1.); v.x+=q.x*wd; gl_Position=projectionMatrix*v; }`;
const FLAME_F = LOOK + `varying vec2 q; varying float vS, vG;
void main(){
  float a=texture2D(patternT,vec2(q.x*.085+vS*.37,q.y*.11-t*.16+vS)).r, b=texture2D(patternT,vec2(q.x*.16-vS,q.y*.15-t*.31+vS*.7)).g, n=(a-.5)*1.5+(b-.5)*.8;
  float x=q.x+n*q.y*1.1, wide=mix(.80,.10,pow(q.y,.75)), f=(1.-smoothstep(0.,1.,abs(x)/wide))*(1.-smoothstep(.45+.4*a,1.,q.y))*smoothstep(0.,.07,q.y); f*=.65+.8*b;
  if(f<.03) discard; float hot=f*(1.25-.75*q.y)*(.65+.5*vG);
  vec3 c=vec3(1.3,.17,.012)*f+vec3(1.8,.62,.045)*pow(hot,2.2)+vec3(.80,.74,.24)*pow(hot,6.);
  float o=smoothstep(.03,.40,f); gl_FragColor=vec4(film(c)*o,o*.80); }`;                          // half glow, half solid
const GLOW_V = LOOK + `attribute vec3 at, seed; varying vec2 q; varying float vG;
void main(){ float g=stateAt(at.xz).g; q=position.xy; vG=g*(.85+.15*sin(t*8.+seed.x*30.)); if(g<.08){ gl_Position=vec4(2.,2.,2.,1.); return; }
  vec4 v=modelViewMatrix*vec4(at+vec3(0.,.45,0.),1.); v.xy+=q*(1.3+1.5*g); v.z+=.9; gl_Position=projectionMatrix*v; }`;
const GLOW_F = `varying vec2 q; varying float vG; void main(){ float r=length(q); if(r>1.) discard; gl_FragColor=vec4(vec3(1.,.36,.08)*pow(1.-r,2.2)*vG*.17,0.); }`;
const SPARK_V = LOOK + `attribute vec3 at, seed; varying vec2 q; varying float vA;
void main(){ float g=stateAt(at.xz).g; q=position.xy; float life=fract(t*(.28+.25*seed.y)+seed.x*7.+seed.z*3.); if(g<.4||seed.z>g){ gl_Position=vec4(2.,2.,2.,1.); return; }
  vec3 p=at+vec3(seed.y-.5,.2,seed.x-.5); p.y+=life*(2.0+2.6*seed.x); p.xz+=wind*life*(.22+.2*seed.z)+vec2(sin(life*11.+seed.x*30.),cos(life*9.+seed.y*30.))*.25*life;
  vA=(1.-life)*(.6+.4*sin(t*20.+seed.x*50.)); vec4 v=modelViewMatrix*vec4(p,1.); v.xy+=q*max(.018,-v.z*.0011)*(.6+.8*seed.y); gl_Position=projectionMatrix*v; }`;
const SPARK_F = `varying vec2 q; varying float vA; void main(){ float r=length(q); if(r>1.) discard; gl_FragColor=vec4(vec3(1.,.62,.22)*(1.-r*r)*vA,0.); }`;

// smoke: each puff is born at a burning cell, rises, spreads and drifts with the simulated wind
const SMOKE_V = LOOK + `attribute vec3 at, seed; varying vec2 q; varying vec3 vSun; varying float vA, vS, vL, vG;
void main(){
  float g=stateAt(at.xz).g; q=position.xy; vS=seed.x*9.+seed.z*4.; vG=g; if(g<.08){ gl_Position=vec4(2.,2.,2.,1.); return; }
  float life=fract(t*(.070+.025*seed.y)+seed.x+seed.z*.37); vL=life; float sp=length(wind);
  vec3 p=at+vec3(seed.y-.5,.45,seed.x-.5)*.9; p.xz+=wind*(life*1.35+life*life*.9); p.y+=life*(10.5-min(sp,12.)*.42)*(.65+.7*seed.y);
  p.xz+=vec2(sin(life*7.+seed.x*20.),cos(life*6.+seed.z*20.))*life*.9;
  float size=.60+life*(3.9+2.0*seed.y); vA=smoothstep(0.,.12,life)*pow(1.-life,1.1)*(.20+.42*g);
  vec4 v=modelViewMatrix*vec4(p,1.); v.xy+=q*size; vSun=mat3(viewMatrix)*sun; gl_Position=projectionMatrix*v; }`;
const SMOKE_F = LOOK + `varying vec2 q; varying vec3 vSun; varying float vA, vS, vL, vG;
void main(){
  float r=length(q); if(r>1.) discard; vec2 p=q*(.10+.05*vL)+vS+vec2(0.,-vL*.16); float a=texture2D(patternT,p).r, b=texture2D(patternT,p*2.7+.3).g, n=a*.7+b*.3;
  float o=vA*smoothstep(1.,.10,r+(n-.42)*1.7); if(o<.006) discard;
  vec3 N=normalize(vec3(q*.9+(vec2(a,b)-.5)*1.1,sqrt(max(0.,1.-r*r))+.15)); float l=max(dot(N,vSun),0.);
  vec3 c=mix(vec3(.055,.045,.040),vec3(.40,.39,.385),smoothstep(0.,.55,vL)*(1.-.35*vG))*(.55+1.0*l)*(.75+.5*n);
  c+=vec3(1.2,.30,.05)*pow(1.-vL,8.)*vG*(.4+n); gl_FragColor=vec4(film(c),o); }`;

const SPRAY_V = LOOK + `uniform vec3 a, b; uniform float dig; varying float vA;
void main(){ vec3 r=position; float life=fract(t*(1.1+.5*r.y)+r.x); vec3 p=mix(a,b,life); p.y+=life*(1.-life)*2.2; p+=(vec3(r.y,r.z,fract(r.x*7.))-.5)*life*vec3(.5,.22,.5);
  if(dig>.5){ p=b+vec3(r.x-.5,0.,r.z-.5)*.8; p.y+=life*(.25+.5*r.y); p.xz+=wind*life*.05; }
  vA=dig>.5?(1.-life)*.5:.55*smoothstep(0.,.06,life); vec4 v=modelViewMatrix*vec4(p,1.); gl_PointSize=clamp((dig>.5?150.:46.)*(.5+1.1*life)/-v.z,1.,24.); gl_Position=projectionMatrix*v; }`;
const SPRAY_F = `uniform float dig; varying float vA; void main(){ float r=length(gl_PointCoord-.5)*2.; if(r>1.) discard; gl_FragColor=vec4(dig>.5?vec3(.52,.40,.28):vec3(.86,.94,1.),vA*(1.-r*r)); }`;
