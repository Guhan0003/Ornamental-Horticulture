import { Suspense, lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import RequireCustomer from '../account/RequireCustomer.jsx'
import CheckoutPage from './CheckoutPage.jsx'
import OrderPage from './OrderPage.jsx'
import OrdersPage from './OrdersPage.jsx'
import PayPage from './PayPage.jsx'
import '../styles/account.css'
import '../styles/orders.css'

// Only someone rating a plant needs it.
const ReviewPage = lazy(() => import('../reviews/ReviewPage.jsx'))

/**
 * Checkout and the customer's orders. Loaded lazily by App.jsx, so a plant
 * page's first load carries none of it, and only for a signed-in customer
 * (RequireCustomer sends anyone else to sign in and back).
 *
 *   /checkout          review and place the order
 *   /orders            their orders
 *   /orders/:id        one order
 *   /orders/:id/pay    the test payment, while payments are simulated
 *   /orders/:id/review/:slug   rate a plant from it, once delivered
 *
 * `area` is which of the two addresses App.jsx matched.
 */
export default function OrdersRoutes({ area }) {
  return (
    <RequireCustomer>
      {area === 'checkout' ? (
        <CheckoutPage />
      ) : (
        <Routes>
          <Route index element={<OrdersPage />} />
          <Route path=":id" element={<OrderPage />} />
          <Route path=":id/pay" element={<PayPage />} />
          <Route
            path=":id/review/:slug"
            element={
              <Suspense fallback={<div className="account-loading">Loading…</div>}>
                <ReviewPage />
              </Suspense>
            }
          />
          <Route path="*" element={<Navigate to="/orders" replace />} />
        </Routes>
      )}
    </RequireCustomer>
  )
}
