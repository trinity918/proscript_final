const express = require('express')
const router = express.Router()
const auth = require('../middleware/auth')
const {
  registerDoctor,
  loginDoctor,
  getCurrentDoctor,
} = require('../controllers/authController')
const {
  registerValidation,
  loginValidation,
} = require('../middleware/validation')

router.post('/register', registerValidation, registerDoctor)
router.post('/login', loginValidation, loginDoctor)
router.get('/me', auth, getCurrentDoctor)

module.exports = router