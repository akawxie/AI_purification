    const C = __CUES__, DUR = __DUR__, D = __DATA__;
    const tl = gsap.timeline({ paused: true });
    const at = (line, i) => C[line].w[i];
    const show = (sel, t, o = {}) => tl.fromTo(sel, { opacity: 0, filter: "blur(8px)", ...(o.from || {}) }, { opacity: o.to ?? 1, filter: "blur(0px)", x: 0, y: 0, duration: o.d || 0.4, ease: "power4.out", stagger: o.stagger || 0 }, t);
    const hide = (sel, t, d = 0.2) => tl.to(sel, { opacity: 0, duration: d, ease: "power2.in" }, t);
    const draw = (sel, t, d = 1) => tl.fromTo(sel, { strokeDashoffset: 110 }, { strokeDashoffset: 0, duration: d, ease: "power2.inOut" }, t);
    const stage = (sel, first) => { if (!first) tl.fromTo(sel, { opacity: 0, filter: "blur(10px)" }, { opacity: 1, filter: "blur(0px)", duration: 0.25, ease: "power2.out" }, 0); tl.to(sel, { opacity: 0, filter: "blur(10px)", duration: 0.22, ease: "power2.in" }, DUR - 0.24); };
