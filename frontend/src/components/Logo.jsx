import { Link } from 'react-router-dom'
import { BRAND } from '../config'
// Placeholder mark. To use your own logo, replace src/assets/logo.svg (or point this import at a .png).
import mark from '../assets/logo.svg'

export default function Logo() {
  return (
    <Link to="/" className="brand" aria-label={`${BRAND} home`}>
      <img src={mark} alt="" />
      <span className="brand-word">{BRAND}</span>
    </Link>
  )
}
