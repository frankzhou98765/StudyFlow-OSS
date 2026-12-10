<script setup lang="ts">
defineProps<{ labels: readonly string[]; progress: number; poster: boolean }>();

// Each contour is a scaled and translated tracing of the same outline.
const outline = Array.from({ length: 100 }, (_, i) => {
  const a = i * 2 * Math.PI / 100;
  const r = 1 + .13 * Math.sin(2*a+.22) + .09 * Math.cos(3*a-1.15) + .075 * Math.sin(5*a+.54) + .025 * Math.cos(7*a+.65);
  const x = 188*r*Math.cos(a) + 22*Math.sin(a);
  const y = 109*r*Math.sin(a) - 37*Math.cos(a);
  return (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
}).join(' ') + 'Z';
const contours = Array.from({ length: 15 }, (_, i) =>
  'translate(' + (159+i*3.3) + ' ' + (92-i*1.65) + ') scale(' + (1-i*.055) + ')');
const trail = 'M33 127C51 115 62 125 82 112S100 89 117 93S145 98 157 80S171 55 192 60S225 73 236 52S248 39 261 31';
</script>

<template>
  <div class="lp-map" aria-hidden="true">
    <svg viewBox="0 0 312 166" focusable="false">
      <defs>
        <path id="lp-contour" :d="outline"/>
        <linearGradient id="lp-map-gradient"><stop offset="0" stop-color="black"/><stop offset=".17" stop-color="white"/></linearGradient>
        <mask id="lp-map-fade"><rect width="312" height="166" fill="url(#lp-map-gradient)"/></mask>
        <mask id="lp-map-trace"><path :d="trail" fill="none" stroke="white" stroke-width="8" stroke-linecap="round" pathLength="1" stroke-dasharray="1" :stroke-dashoffset="1-progress"/></mask>
      </defs>
      <g class="lp-terrain" mask="url(#lp-map-fade)">
        <use v-for="transform in contours" :key="transform" href="#lp-contour" :transform="transform" vector-effect="non-scaling-stroke"/>
      </g>
      <path class="lp-cart-mark" fill="none" d="M24 27h6m-3-3v6m237 100h6m-3-3v6M112 11h5m-2.5-2.5v5"/>
      <path class="lp-trail" :d="trail" :opacity="poster ? 1 : .38"/>
      <path class="lp-route-ink" :d="trail" mask="url(#lp-map-trace)"/>
      <g class="lp-pin"><circle cx="33" cy="127" r="4.2"/><circle cx="157" cy="80" r="4.2"/><circle cx="261" cy="31" r="6.2"/></g>
      <circle class="lp-core" cx="261" cy="31" r="2.3"/>
      <g class="lp-annotation"><text x="39" y="149">{{ labels[0] }}</text><text x="130" y="65">{{ labels[1] }}</text><text x="247" y="20">{{ labels[2] }}</text></g>
    </svg>
  </div>
</template>
