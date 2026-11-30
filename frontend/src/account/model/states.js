/**
 * India's 28 states and 8 union territories, for the address form's state list.
 *
 * Spelt exactly as the server stores them (backend/app/services/accounts/
 * pincode.py, STATES and UNION_TERRITORIES), so the state a customer picks here
 * is saved as it was picked and the delivery window the server works out from it
 * matches what the form showed. The two lists must change together; a test reads
 * the server's file and fails if they drift apart.
 */

export const STATES = Object.freeze([
  'Andhra Pradesh',
  'Arunachal Pradesh',
  'Assam',
  'Bihar',
  'Chhattisgarh',
  'Goa',
  'Gujarat',
  'Haryana',
  'Himachal Pradesh',
  'Jharkhand',
  'Karnataka',
  'Kerala',
  'Madhya Pradesh',
  'Maharashtra',
  'Manipur',
  'Meghalaya',
  'Mizoram',
  'Nagaland',
  'Odisha',
  'Punjab',
  'Rajasthan',
  'Sikkim',
  'Tamil Nadu',
  'Telangana',
  'Tripura',
  'Uttar Pradesh',
  'Uttarakhand',
  'West Bengal',
])

export const UNION_TERRITORIES = Object.freeze([
  'Andaman and Nicobar Islands',
  'Chandigarh',
  'Dadra and Nagar Haveli and Daman and Diu',
  'Delhi',
  'Jammu and Kashmir',
  'Ladakh',
  'Lakshadweep',
  'Puducherry',
])

export const STATES_AND_UNION_TERRITORIES = Object.freeze([...STATES, ...UNION_TERRITORIES])

const KNOWN = new Set(STATES_AND_UNION_TERRITORIES)

/** Whether `value` is one of the 36, in its stored spelling. */
export const isState = (value) => KNOWN.has(value)
