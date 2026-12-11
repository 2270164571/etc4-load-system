<script setup lang="ts">
defineProps<{
  activated: boolean
  expired?: boolean
}>()
</script>

<template>
  <div class="gh-art-stage" :class="{ activated, expired: Boolean(expired) }">
    <Transition name="gh-art-pop" mode="out-in">
      <!-- Activated: rich celebratory achievement crest -->
      <div v-if="activated && !expired" key="active" class="gh-art-inner">
        <svg
          class="gh-art-svg"
          viewBox="0 0 360 154"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          aria-label="恭喜成功激活"
        >
          <defs>
            <radialGradient id="gh-halo-ok" cx="50%" cy="50%" r="50%">
              <stop offset="0%" stop-color="#bbf7d0" stop-opacity="0.85" />
              <stop offset="65%" stop-color="#dcfce7" stop-opacity="0.45" />
              <stop offset="100%" stop-color="#dcfce7" stop-opacity="0" />
            </radialGradient>
            <linearGradient id="gh-gold" x1="155" y1="30" x2="205" y2="95" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="#fde047" />
              <stop offset="50%" stop-color="#fbbf24" />
              <stop offset="100%" stop-color="#d97706" />
            </linearGradient>
            <linearGradient id="gh-shield" x1="180" y1="22" x2="180" y2="118" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="#256f52" />
              <stop offset="100%" stop-color="#144332" />
            </linearGradient>
            <linearGradient id="gh-ribbon" x1="128" y1="106" x2="232" y2="106" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="#166534" />
              <stop offset="50%" stop-color="#1c5b43" />
              <stop offset="100%" stop-color="#166534" />
            </linearGradient>
          </defs>

          <!-- Ambient glow & orbital rings -->
          <circle cx="180" cy="74" r="70" fill="url(#gh-halo-ok)" />
          <circle cx="180" cy="74" r="56" stroke="#86efac" stroke-width="1.4" stroke-dasharray="4 4" />
          <circle cx="180" cy="74" r="66" stroke="#bbf7d0" stroke-width="1" stroke-dasharray="2 6" />

          <!-- Left & right floating mini exam/cloud cards -->
          <g opacity="0.92">
            <rect x="44" y="46" width="44" height="54" rx="8" fill="#ffffff" stroke="#bfe0c9" stroke-width="1.4" />
            <path d="M53 58H79M53 66H75M53 74H71" stroke="#86efac" stroke-width="2.2" stroke-linecap="round" />
            <circle cx="77" cy="88" r="6" fill="#e6f4ea" />
            <path d="M74.5 88L76.3 89.8L79.8 86.2" stroke="#16a34a" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" />
          </g>
          <g opacity="0.92">
            <rect x="272" y="46" width="44" height="54" rx="8" fill="#ffffff" stroke="#bfe0c9" stroke-width="1.4" />
            <path d="M288 64C288 59.6 291.6 56 296 56C299.6 56 302.6 58.4 303.6 61.7C306.6 62.2 309 64.8 309 68C309 71.5 306.1 74.4 302.6 74.4H287.4C284.4 74.4 282 72 282 69C282 66.3 284 64.1 286.6 63.7" fill="#e6f4ea" stroke="#1c5b43" stroke-width="1.5" stroke-linecap="round" />
            <path d="M294 84V92M294 92L290.5 88.5M294 92L297.5 88.5" stroke="#16a34a" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </g>

          <!-- Dashed connection arcs -->
          <path d="M94 74H118" stroke="#6ee7b7" stroke-width="1.8" stroke-dasharray="3 3" stroke-linecap="round" />
          <path d="M242 74H266" stroke="#6ee7b7" stroke-width="1.8" stroke-dasharray="3 3" stroke-linecap="round" />

          <!-- Laurel wreath left & right -->
          <g stroke="#1c5b43" stroke-width="1.6" stroke-linecap="round" fill="#86efac" fill-opacity="0.5">
            <path d="M126 98C118 84 118 64 126 50" fill="none" />
            <ellipse cx="117" cy="86" rx="5.5" ry="2.8" transform="rotate(-35 117 86)" />
            <ellipse cx="115" cy="73" rx="5.5" ry="2.8" transform="rotate(-15 115 73)" />
            <ellipse cx="118" cy="60" rx="5.5" ry="2.8" transform="rotate(15 118 60)" />
            <path d="M234 98C242 84 242 64 234 50" fill="none" />
            <ellipse cx="243" cy="86" rx="5.5" ry="2.8" transform="rotate(35 243 86)" />
            <ellipse cx="245" cy="73" rx="5.5" ry="2.8" transform="rotate(15 245 73)" />
            <ellipse cx="242" cy="60" rx="5.5" ry="2.8" transform="rotate(-15 242 60)" />
          </g>

          <!-- Confetti & sparkles -->
          <g class="gh-sparkle">
            <path d="M108 30L111 37L118 40L111 43L108 50L105 43L98 40L105 37Z" fill="#f59e0b" />
            <path d="M252 28L254.5 34L260.5 36.5L254.5 39L252 45L249.5 39L243.5 36.5L249.5 34Z" fill="#1c5b43" />
            <path d="M132 20L133.5 23.5L137 25L133.5 26.5L132 30L130.5 26.5L127 25L130.5 23.5Z" fill="#34d399" />
            <path d="M228 19L229.5 22.5L233 24L229.5 25.5L228 29L226.5 25.5L223 24L226.5 22.5Z" fill="#fbbf24" />
          </g>
          <circle cx="96" cy="108" r="3.5" fill="#34d399" />
          <circle cx="264" cy="106" r="4" fill="#fbbf24" />
          <rect x="66" y="28" width="6" height="6" rx="1.5" transform="rotate(25 66 28)" fill="#fcd34d" />
          <rect x="288" y="26" width="6" height="6" rx="1.5" transform="rotate(-20 288 26)" fill="#6ee7b7" />
          <path d="M26 78C30 73 36 73 40 78" stroke="#fbbf24" stroke-width="2" stroke-linecap="round" />
          <path d="M320 76C324 71 330 71 334 76" stroke="#34d399" stroke-width="2" stroke-linecap="round" />

          <!-- Central Achievement Shield -->
          <path
            d="M180 20L218 34V65C218 89.5 201 107.5 180 116C159 107.5 142 89.5 142 65V34L180 20Z"
            fill="url(#gh-shield)"
          />
          <path
            d="M180 27L211 38.5V65C211 85.5 196.5 100.5 180 108C163.5 100.5 149 85.5 149 65V38.5L180 27Z"
            stroke="#a7f3d0"
            stroke-opacity="0.45"
            stroke-width="1.5"
          />

          <!-- Golden Star inside shield -->
          <path
            d="M180 39L187 53.2L202.7 55.5L191.3 66.5L194 82.1L180 74.7L166 82.1L168.7 66.5L157.3 55.5L173 53.2L180 39Z"
            fill="url(#gh-gold)"
            stroke="#fef3c7"
            stroke-width="1.5"
            stroke-linejoin="round"
          />

          <!-- Bottom celebratory ribbon -->
          <path d="M132 106L144 102L144 118L132 114L137 110Z" fill="#14532d" />
          <path d="M228 106L216 102L216 118L228 114L223 110Z" fill="#14532d" />
          <rect x="142" y="100" width="76" height="20" rx="5" fill="url(#gh-ribbon)" stroke="#a7f3d0" stroke-width="1.2" />
          <text x="180" y="113.5" text-anchor="middle" fill="#ffffff" font-size="9.5" font-weight="700" letter-spacing="1.4">
            ACTIVATED
          </text>

          <!-- Verified check seal -->
          <circle cx="212" cy="89" r="14" fill="#ffffff" />
          <circle cx="212" cy="89" r="11.2" fill="#16a34a" />
          <path d="M206.8 89.2L210.4 92.8L217.4 85.6" stroke="#ffffff" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" />
        </svg>

        <div class="gh-art-title ok">恭喜成功激活！已解锁云端同步权限</div>
        <div class="gh-art-sub">可直接从云端仓库高速拉取官方试卷、答案与音频资源</div>
      </div>

      <!-- Unactivated / Expired: rich waiting-to-activate scene -->
      <div v-else key="inactive" class="gh-art-inner">
        <svg
          class="gh-art-svg"
          viewBox="0 0 360 150"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          role="img"
          aria-label="尚未激活"
        >
          <!-- Ambient dashed circles -->
          <circle cx="180" cy="72" r="56" fill="#eef2f6" />
          <circle cx="180" cy="72" r="48" stroke="#cbd5e1" stroke-width="1.4" stroke-dasharray="5 5" />
          <circle cx="180" cy="72" r="64" stroke="#e2e8f0" stroke-width="1" stroke-dasharray="2 5" />

          <!-- Decorative floating elements -->
          <circle cx="110" cy="36" r="3" fill="#cbd5e1" />
          <circle cx="250" cy="38" r="3" fill="#cbd5e1" />
          <circle cx="104" cy="108" r="2.5" fill="#cbd5e1" />
          <circle cx="256" cy="106" r="2.5" fill="#cbd5e1" />
          <path d="M126 26L128 30L132 32L128 34L126 38L124 34L120 32L124 30Z" fill="#cbd5e1" />
          <path d="M234 26L236 30L240 32L236 34L234 38L232 34L228 32L232 30Z" fill="#cbd5e1" />

          <!-- Left: GitHub Star prompt mini card -->
          <g>
            <rect x="40" y="46" width="54" height="52" rx="10" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.4" />
            <circle cx="67" cy="65" r="11" fill="#f1f5f9" />
            <path d="M67 58.5L68.9 62.4L73.2 63L70.1 66L70.8 70.3L67 68.3L63.2 70.3L63.9 66L60.8 63L65.1 62.4L67 58.5Z" fill="#cbd5e1" stroke="#94a3b8" stroke-width="1.1" stroke-linejoin="round" />
            <path d="M53 84H81" stroke="#cbd5e1" stroke-width="2.2" stroke-linecap="round" />
          </g>

          <!-- Right: Locked exam cloud mini card -->
          <g>
            <rect x="266" y="46" width="54" height="52" rx="10" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.4" />
            <path d="M286 67C286 63.1 289.1 60 293 60C296.1 60 298.8 62.1 299.7 65C302.3 65.4 304.4 67.7 304.4 70.5C304.4 73.6 301.9 76.1 298.8 76.1H285.5C282.9 76.1 280.8 74 280.8 71.4C280.8 69 282.6 67.1 284.9 66.8" fill="#f1f5f9" stroke="#94a3b8" stroke-width="1.4" stroke-linecap="round" />
            <path d="M279 84H307" stroke="#cbd5e1" stroke-width="2.2" stroke-linecap="round" />
          </g>

          <!-- Dashed paths to center -->
          <path d="M98 72H134" stroke="#cbd5e1" stroke-width="1.6" stroke-dasharray="3 3" stroke-linecap="round" />
          <path d="M226 72H262" stroke="#cbd5e1" stroke-width="1.6" stroke-dasharray="3 3" stroke-linecap="round" />

          <!-- Center unlit badge card -->
          <rect x="142" y="28" width="76" height="88" rx="16" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.8" />
          <rect x="149" y="35" width="62" height="74" rx="11" stroke="#f1f5f9" stroke-width="1.4" />

          <!-- Unlit hollow Star -->
          <path
            d="M180 46L185.6 57.4L198.2 59.2L189.1 68.1L191.2 80.6L180 74.7L168.8 80.6L170.9 68.1L161.8 59.2L174.4 57.4L180 46Z"
            fill="#f1f5f9"
            stroke="#94a3b8"
            stroke-width="1.7"
            stroke-linejoin="round"
          />

          <!-- Keyhole line -->
          <rect x="162" y="92" width="36" height="6" rx="3" fill="#e2e8f0" />

          <!-- Lock / Expired badge -->
          <circle cx="212" cy="96" r="14" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.5" />
          <template v-if="expired">
            <circle cx="212" cy="96" r="10.5" fill="#fef2f2" />
            <path d="M212 90.5V96.2L215.5 98.2" stroke="#dc2626" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </template>
          <template v-else>
            <rect x="207" y="95" width="10" height="8" rx="2" fill="#64748b" />
            <path d="M209.2 95V92.5C209.2 91 210.4 89.8 212 89.8C213.6 89.8 214.8 91 214.8 92.5V95" stroke="#64748b" stroke-width="1.7" stroke-linecap="round" />
          </template>
        </svg>

        <div class="gh-art-title muted">
          {{ expired ? '授权已过期 · 请重新前往 GitHub 点赞激活' : '可惜尚未激活 · 点亮 GitHub Star 即可解锁' }}
        </div>
        <div class="gh-art-steps" aria-label="激活步骤">
          <span class="gh-step-pill">1. 前往 GitHub 点赞</span>
          <span class="gh-step-arrow" aria-hidden="true">→</span>
          <span class="gh-step-pill">2. 自动签发密钥</span>
          <span class="gh-step-arrow" aria-hidden="true">→</span>
          <span class="gh-step-pill">3. 解锁云端拉取</span>
        </div>
      </div>
    </Transition>
  </div>
</template>

<style scoped>
.gh-art-stage {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 14px 14px 16px;
  margin-bottom: 12px;
  border-radius: 14px;
  background: #f8fafc;
  border: 1px dashed #cbd5e1;
  transition: background-color 240ms ease, border-color 240ms ease, box-shadow 240ms ease;
}
.gh-art-stage.activated:not(.expired) {
  background: linear-gradient(145deg, #f3faf5 0%, #e7f6ec 100%);
  border: 1px solid #b5dec2;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.8);
}
.gh-art-inner {
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 5px;
}
.gh-art-svg {
  width: 100%;
  max-width: 340px;
  height: auto;
  display: block;
}
.gh-art-title {
  font-size: 13.5px;
  font-weight: 700;
  letter-spacing: 0.2px;
}
.gh-art-title.ok {
  color: #1c5b43;
}
.gh-art-title.muted {
  color: #475569;
}
.gh-art-sub {
  font-size: 12px;
  color: #2f6c54;
}
.gh-art-steps {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 4px;
}
.gh-step-pill {
  font-size: 11.5px;
  font-weight: 600;
  color: #475569;
  background: #ffffff;
  border: 1px solid #dbe3ec;
  padding: 3px 9px;
  border-radius: 999px;
}
.gh-step-arrow {
  font-size: 11.5px;
  color: #94a3b8;
}
.gh-sparkle {
  transform-origin: 180px 40px;
  animation: gh-twinkle 3.2s ease-in-out infinite;
}
@keyframes gh-twinkle {
  0%, 100% {
    opacity: 0.88;
    transform: scale(1);
  }
  50% {
    opacity: 1;
    transform: scale(1.03);
  }
}
.gh-art-pop-enter-active {
  transition: opacity 220ms ease, transform 240ms cubic-bezier(0.16, 1, 0.3, 1);
}
.gh-art-pop-leave-active {
  transition: opacity 140ms ease;
}
.gh-art-pop-enter-from {
  opacity: 0;
  transform: scale(0.96);
}
.gh-art-pop-leave-to {
  opacity: 0;
}
@media (prefers-reduced-motion: reduce) {
  .gh-sparkle {
    animation: none;
  }
  .gh-art-stage,
  .gh-art-pop-enter-active,
  .gh-art-pop-leave-active {
    transition: none;
  }
}
</style>
