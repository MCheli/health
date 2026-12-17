<template>
  <footer class="w-full max-w-5xl mx-auto px-4 pt-6 pb-[max(2rem,env(safe-area-inset-bottom))] text-sm muted flex flex-col sm:flex-row sm:items-center gap-x-4 gap-y-2">
    <span class="flex items-start gap-2">
      <svg viewBox="0 0 24 24" class="w-4 h-4 mt-0.5 shrink-0" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" aria-hidden="true"><path d="M12 11v6M12 7.5v.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" /></svg>
      Scores describe trends in your own data. They are not a diagnosis or medical advice.
    </span>
    <RouterLink to="/privacy" class="underline underline-offset-2 sm:ml-auto">Privacy policy</RouterLink>
  </footer>
</template>
