import { reactive } from 'vue'

/** 页面上下文：供 AppHeader 显示页面标题与面包屑 chip（页面可覆盖路由默认值） */
const state = reactive({
  title: '',
  context: '',
})

export function usePageContext() {
  function setTitle(title: string): void {
    state.title = title
  }

  function setContext(context: string): void {
    state.context = context
  }

  return { pageContext: state, setTitle, setContext }
}
