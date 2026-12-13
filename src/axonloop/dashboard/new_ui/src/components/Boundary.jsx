// Catches a render error so one broken view shows a message instead of a blank page.
import {Component} from 'react';

export class Boundary extends Component {
  constructor(props) {
    super(props);
    this.state = {error: null};
  }
  static getDerivedStateFromError(error) {
    return {error};
  }
  componentDidCatch(error, info) {
    console.error('AxonLoop view failed to render', error, info && info.componentStack);
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div role="alert" style={{padding: 24, maxWidth: 640}}>
        <h2 style={{fontSize: 16, margin: '0 0 8px'}}>This view could not be shown</h2>
        <p className="muted tiny" style={{margin: '0 0 12px'}}>{String(this.state.error && this.state.error.message || this.state.error)}</p>
        <button className="btn small" onClick={() => this.setState({error: null})}>Try again</button>
      </div>
    );
  }
}
