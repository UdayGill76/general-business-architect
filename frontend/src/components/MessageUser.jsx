export default function MessageUser({ text }) {
  return (
    <div className="message-row user">
      <div className="message-bubble user-bubble">{text}</div>
    </div>
  );
}
