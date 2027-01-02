/* Offline, transparent COT + shunt lamp approximation. Units: us, uF, uH, ohm.
   No manufacturer device model. All inputs originate in the fixed Python suite. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <limits.h>

enum { VOUT, AUX, LAMP, COIL, FB, PASS, SOURCE, ILDO, N };
typedef struct {
    double lo[N], hi[N], sum[N], from, to;
    int onsets, offzero, n;
} Sample;

static void reset(Sample *a,double start) {
    *a=(Sample){0};
    a->from=start;
    for(int i=0;i<N;i++){ a->lo[i]=1e6; a->hi[i]=-1e6; }
}

static void finish(Sample *a, double end){
    printf("W %.4f %.4f %d %d %d",a->from,end,a->n,a->onsets,a->offzero);
    for(int i=0;i<N;i++)printf(" %.10g %.10g %.10g",a->lo[i],a->sum[i]/a->n,a->hi[i]);
    putchar('\n');
}

static double clamp(double v,double lo,double hi) {
    return v<lo?lo:(v>hi?hi:v);
}

int main(void) {
    int step,mode;
    double vin,ref,rt,rb,ca,ind,cap,ron,set5,auxcap,lamp;
    if(scanf("%d%d%lf%lf%lf%lf%lf%lf%lf%lf%lf%lf%lf",&step,&mode,&vin,&ref,&rt,&rb,&ca,&ind,&cap,&ron,&set5,&auxcap,&lamp)!=13)return 1;
    if((step!=5&&step!=10)||mode<0||mode>2||vin<20.||vin>65.)return 2;
    if(mode==2)rb*=1.25;
    const double dt=step*.001;
    const int per=1000/step,ton=(int)round(400.*ron/(vin*step)), minoff=(ton*step<300?250:50)/step;
    if(ton<=0||ton*step<50||ton*step>10000||minoff<1)return 3;
    const int end=22500*per;
    const double cb=.000056,ra=453000,rdcr=.186;
    double v=ref*(1+rt/rb),i=.25,bias=0,ac=v-ref,aux=set5-.014;
    double light=.05; int bright=0,remaining=0,wait=0;
    double energy=0,initial=.5*(ind*i*i+cap*v*v+ca*bias*bias+cb*ac*ac);
    double error=0,last=0,peakrise=0,lastfb=0,minrise=10;
    int counts=0,limited=0;
    Sample w;
    reset(&w,0.);
    for(int k=0;k<end;k++){
        const double t=k*dt;
        const double ramp=bias+v, fb=ramp-ac;
        const int brake=k>=2000*per;
        const double target=brake?.2:.0495340564;
        if(light<=target-.04) bright=1;
        if(light>=target+.04) bright=0;
        if(!remaining && !wait && fb<=ref && i<.95){
            remaining=ton;
            w.onsets++;
            lastfb=fb;
        }
        int on=remaining>0;
        int coast=(!on && i<=0.);
        if(coast)w.offzero++;
        const double sw=on?vin-.725*i:coast?v:-.330*i;
        const double ir=(sw-ramp)/ra;
        const double ic=(fb-v)/rt+fb/rb;
        const double pass=clamp(4*(set5-aux),0.,clamp((v-aux)/1.25,0.,.2));
        // 50 mA external + reference, window, input pull-up and drive allowances.
        const double load5=brake?.055:.0555;
        const double demand=.150+.008+pass+(bright?light:0.);
        const double a[N]={v,aux,light,i,fb,(v-aux)*pass,on?vin*(i+ir):0.,pass};
        for(int j=0;j<N;j++){
            if(a[j]<w.lo[j])w.lo[j]=a[j];
            if(a[j]>w.hi[j])w.hi[j]=a[j];
            w.sum[j]+=a[j];
        }
        w.n++;
        if(mode==1 && k>=1980*per && k<=2060*per){
            printf("T %.6f %d %d %.10g %.10g %.10g %.10g %.10g %.10g %.10g %.10g %.10g\n",
                t,on,coast,i,v,ramp,fb,sw,demand,aux,light,pass);
        }
        // Second-order midpoint. The two states are V(ramp)-V(out) and
        // V(ramp)-V(fb). The drop to zero is clipped in discontinuous mode.
        const double mid_i=clamp(i+.5*dt*(sw-v-rdcr*i)/ind,0.,10.);
        const double mid_v=v+.5*dt*(i-demand+ir-fb/rb)/cap;
        const double mid_x=bias+.5*dt*(ir-ic)/ca;
        const double mid_y=ac+.5*dt*ic/cb;
        const double mid_fb=mid_x+mid_v-mid_y;
        const double mid_sw=on?vin-.725*mid_i:coast?mid_v:-.330*mid_i;
        const double mid_ir=(mid_sw-mid_v-mid_x)/ra;
        const double mid_ic=(mid_fb-mid_v)/rt+mid_fb/rb;
        const double mid_aux=aux+.5*dt*(pass-load5)/auxcap;
        const double mid_pass=clamp(4*(set5-mid_aux),0.,clamp((mid_v-mid_aux)/1.25,0.,.2));
        const double lamp_r=bright?5.:4.79;
        const double mid_light=light+.5*dt*((bright?v:0.)-lamp-lamp_r*light)/330.;
        const double mid_load=.158+mid_pass+(bright?mid_light:0.);
        // Integrate terminal power less resistor losses. Separately compare
        // against changes in the four stored-energy terms every 100 us.
        const double drop=mid_v-mid_fb;
        energy+=dt*(mid_sw*(mid_i+mid_ir)-rdcr*mid_i*mid_i-mid_load*mid_v
                  -ra*mid_ir*mid_ir-mid_fb*mid_fb/rb-drop*drop/rt);
        i=clamp(i+dt*(mid_sw-mid_v-rdcr*mid_i)/ind,0.,10.);
        bias+=dt*(mid_ir-mid_ic)/ca;
        ac+=dt*mid_ic/cb;
        v+=dt*(mid_i-mid_load+mid_ir-mid_fb/rb)/cap;
        aux+=dt*(mid_pass-load5)/auxcap;
        light+=dt*((bright?mid_v:0.)-lamp-lamp_r*mid_light)/330.;
        // Clamp conduction at zero under the external passive load.
        if(light<0)light=0;
        if(on){
            remaining--;
            if(i>=1.25){remaining=0;limited++;}
            if(!remaining){
                wait=minoff;
                if(k>=1000*per){
                    const double rise=v+bias-ac-lastfb;
                    if(rise>peakrise)peakrise=rise;
                    if(rise<minrise)minrise=rise;
                    last+=rise;counts++;
                }
            }
        }else if(wait)wait--;
        if((k+1)%(100*per)==0){
            if(!isfinite(v)||!isfinite(fb)||!isfinite(light)||!isfinite(aux)||!isfinite(i))return 4;
            const double stored=.5*(ind*i*i+cap*v*v+ca*bias*bias+cb*ac*ac);
            const double diff=fabs(stored-initial-energy);
            if(diff>error)error=diff;
            finish(&w,(k+1)*dt);
            reset(&w,(k+1)*dt);
        }
    }
    if(!counts)return 5;
    printf("E %d %d %.10g %.10g %.10g %.10g\n",ton*step,limited,minrise,last/counts,peakrise,error);
    return 0;
}
