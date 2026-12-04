import { render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import DashboardLayout from './layout'

const auth = vi.hoisted(() => ({ isLoading: true, isAuthenticated: false }))
const router = vi.hoisted(() => ({ push: vi.fn() }))
vi.mock('@/lib/hooks/use-auth', () => ({ useAuth: () => auth }))
vi.mock('next/navigation', () => ({ useRouter: () => router }))
vi.mock('@/components/layout/AppSidebar', () => ({ AppSidebar: () => null }))
vi.mock('@/components/common/CommandPalette', () => ({ CommandPalette: () => null }))

beforeEach(() => {
  router.push.mockClear()
})

it('shows the public frame during validation and reveals content after sign-in', () => {
  Object.assign(auth, { isLoading: true, isAuthenticated: true })
  const page = <DashboardLayout>Private content</DashboardLayout>
  const view = render(page)
  expect(screen.getByRole('status')).toHaveTextContent('Opening your workspace')
  expect(screen.queryByText('Private content')).toBeNull()
  auth.isLoading = false
  view.rerender(<DashboardLayout>Private content</DashboardLayout>)
  expect(screen.getByText('Private content')).toBeInTheDocument()
})

it('redirects signed-out users without rendering private content', () => {
  Object.assign(auth, { isLoading: false, isAuthenticated: false })
  render(<DashboardLayout>Private content</DashboardLayout>)
  expect(screen.queryByText('Private content')).toBeNull()
  expect(router.push).toHaveBeenCalledWith('/login')
})
