import { render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { usePathname } from 'next/navigation'
import { getConfig, resetConfig } from '@/lib/config'
import { ConnectionGuard } from './ConnectionGuard'

vi.mock('@/lib/config', () => ({
  getConfig: vi.fn(),
  resetConfig: vi.fn(),
}))

describe('ConnectionGuard', () => {
  beforeEach(() => {
    vi.mocked(usePathname).mockReturnValue('/login')
    vi.mocked(getConfig).mockReset()
    vi.mocked(resetConfig).mockReset()
    vi.mocked(getConfig).mockImplementation(() => new Promise(() => {}))
  })

  it('renders the page while reusing the pending connection check', async () => {
    render(
      <ConnectionGuard>
        <p>Login form</p>
      </ConnectionGuard>,
    )

    expect(screen.getByText('Login form')).toBeInTheDocument()
    await waitFor(() => expect(getConfig).toHaveBeenCalledOnce())
    expect(resetConfig).not.toHaveBeenCalled()
  })
})
