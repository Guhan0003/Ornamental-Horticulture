import { useLayoutEffect } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import './admin.css'
import { AuthProvider } from './AuthContext.jsx'
import RequireAuth from './RequireAuth.jsx'
import AdminLayout from './components/AdminLayout.jsx'
import Login from './pages/Login.jsx'
import AllPlants from './pages/AllPlants.jsx'
import AddPlant from './pages/AddPlant.jsx'
import EditPlant from './pages/EditPlant.jsx'
import Settings from './pages/Settings.jsx'
import Payments from './pages/Payments.jsx'
import Orders from './pages/Orders.jsx'
import Reviews from './pages/Reviews.jsx'
import PackingSlip from './orders/PackingSlip.jsx'

/**
 * The public pages are cream; the dashboard keeps its dark forest palette. This
 * switches the page over while the dashboard is open, and back when it closes.
 */
function useDarkChrome() {
  useLayoutEffect(() => {
    const meta = document.querySelector('meta[name="theme-color"]')
    const previous = meta?.getAttribute('content')

    document.body.classList.add('is-admin')
    meta?.setAttribute('content', '#0c1f14')

    return () => {
      document.body.classList.remove('is-admin')
      if (previous) meta?.setAttribute('content', previous)
    }
  }, [])
}

/**
 * Everything behind /admin, in one module.
 *
 * It is imported lazily, so the dashboard — its pages, its stylesheet and the
 * sign-in machinery — is downloaded only by someone who opens it, and never by
 * a customer scanning a label in a shop.
 */
export default function AdminRoutes() {
  useDarkChrome()

  return (
    <AuthProvider>
      <Routes>
        <Route path="login" element={<Login />} />

        {/* The packing slip prints on its own plain page, without the dashboard's bar. */}
        <Route
          path="orders/:publicId/slip"
          element={
            <RequireAuth>
              <PackingSlip />
            </RequireAuth>
          }
        />

        <Route
          element={
            <RequireAuth>
              <AdminLayout />
            </RequireAuth>
          }
        >
          <Route index element={<AllPlants />} />
          <Route path="new" element={<AddPlant />} />
          <Route path="plants/:slug" element={<EditPlant />} />
          <Route path="settings" element={<Settings />} />
          <Route path="orders" element={<Orders />} />
          <Route path="reviews" element={<Reviews />} />
          <Route path="payments" element={<Payments />} />
        </Route>

        <Route path="*" element={<Navigate to="/admin" replace />} />
      </Routes>
    </AuthProvider>
  )
}
