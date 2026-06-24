import React from 'react'

/**
 * Lightweight error boundary for the AI recommendation section.
 * If a recommendation field arrives in an unexpected shape and throws during
 * render, this contains the failure to the recommendation panel instead of
 * blanking the whole page (React unmounts the tree on an uncaught render error).
 */
class RecommendationErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false }
  }

  static getDerivedStateFromError() {
    return { hasError: true }
  }

  componentDidCatch(error, info) {
    console.error('Recommendation render error:', error, info)
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-4 bg-amber-50 border border-amber-200 rounded mb-4 text-sm text-amber-800">
          The AI recommendation could not be displayed due to an unexpected data
          format. The rest of the analysis is unaffected.
        </div>
      )
    }
    return this.props.children
  }
}

export default RecommendationErrorBoundary
