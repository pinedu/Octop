import {
  ConnectorLogo as UpstreamConnectorLogo,
  MAIL_PROVIDERS,
  INLINE_CREDENTIAL_GUIDE_KINDS,
  HIDE_INLINE_FIELD_GUIDE_KINDS,
  mailProviderById,
  connectorAccent,
  type MailProviderId,
} from "@upstream/pages/Agent/Connectors/connectorDefs.tsx";

export {
  MAIL_PROVIDERS,
  INLINE_CREDENTIAL_GUIDE_KINDS,
  HIDE_INLINE_FIELD_GUIDE_KINDS,
  mailProviderById,
  connectorAccent,
  type MailProviderId,
};

export function ConnectorLogo(props: {
  kind: string;
  icon?: string | null;
  size?: number;
}) {
  if (props.kind === "qxb" || props.icon === "qxb") {
    const size = props.size ?? 22;
    return (
      <img
        src="/logo_mark.svg"
        alt=""
        style={{
          width: size,
          height: size,
          objectFit: "contain",
          borderRadius: 6,
          display: "block",
        }}
        draggable={false}
      />
    );
  }
  return <UpstreamConnectorLogo {...props} />;
}
