// Compatibility response for clients using the retired endpoint.
Deno.serve(() => Response.json({ success: false, message: "Update Shell Trade to use the new API." }, { status: 410 }));
