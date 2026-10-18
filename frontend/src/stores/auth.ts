import { defineStore } from 'pinia'
import { ref } from 'vue'
import { loginApi } from '@/api/auth'
import { TOKEN_KEY, USER_KEY } from '@/api/http'
import type { UserPublic } from '@/types/api'

function readStoredUser(): UserPublic | null {
  try {
    return JSON.parse(localStorage.getItem(USER_KEY) ?? 'null') as UserPublic | null
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', () => {
  const token = ref<string | null>(localStorage.getItem(TOKEN_KEY))
  const user = ref<UserPublic | null>(readStoredUser())

  async function login(username: string, password: string): Promise<void> {
    const result = await loginApi(username, password)
    token.value = result.access_token
    user.value = result.user
    localStorage.setItem(TOKEN_KEY, result.access_token)
    localStorage.setItem(USER_KEY, JSON.stringify(result.user))
  }

  function logout(): void {
    token.value = null
    user.value = null
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  }

  return { token, user, login, logout }
})
