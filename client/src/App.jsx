import {
  BrowserRouter as Router,
  Routes,
  Route,
  Navigate,
} from 'react-router-dom'

import { AuthProvider } from './context/AuthContext'
import ProtectedRoute from './components/ProtectedRoute'

import Login from './pages/Login'
import DoctorVerification from './pages/VerifyDoctor'
import Dashboard from './pages/Dashboard'
import CreatePrescription from './pages/CreatePrescription'
import OngoingPrescriptions from './pages/OngoingPrescription'
import Prescription from './pages/Prescription'
import ExpiredPrescription from './pages/ExpiredPrescription'
import PatientHistory from './pages/PatientHistory'
import PatientList from './pages/PatientList'

function App() {
  return (
    <div className="font-Inter">
      <Router>
        <AuthProvider>
          <Routes>
            {/* Public routes */}
            <Route path="/" element={<Login />} />
            <Route path="/login" element={<Login />} />
            <Route path="/sign-in/*" element={<Login />} />
            <Route path="/sign-up/*" element={<Login />} />

            {/* Protected routes */}
            <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
            <Route path="/create-prescription" element={<ProtectedRoute><CreatePrescription /></ProtectedRoute>} />
            <Route path="/ongoing-prescriptions" element={<ProtectedRoute><OngoingPrescriptions /></ProtectedRoute>} />
            <Route path="/prescription/:id" element={<ProtectedRoute><Prescription /></ProtectedRoute>} />
            <Route path="/doctor-verification" element={<DoctorVerification />} />
            <Route path="/expired-prescriptions" element={<ProtectedRoute><ExpiredPrescription /></ProtectedRoute>} />
            <Route path="/patient-list" element={<ProtectedRoute><PatientList /></ProtectedRoute>} />
            <Route path="/patient-history/:email" element={<ProtectedRoute><PatientHistory /></ProtectedRoute>} />
          </Routes>
        </AuthProvider>
      </Router>
    </div>
  )
}

export default App
